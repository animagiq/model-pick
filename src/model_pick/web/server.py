"""Local loopback ThreadingHTTPServer and JSON/SSE API for Control Plane."""

from __future__ import annotations

import json
import queue
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from model_pick.runtime import ConflictError, ControlPlaneCoordinator, DebounceError
from model_pick.web.security import is_loopback_host, validate_csrf_headers
from model_pick.web.ui import render_control_plane_html


class ControlPlaneHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        coordinator: ControlPlaneCoordinator,
    ) -> None:
        self.coordinator = coordinator
        super().__init__(server_address, ControlPlaneHandler)


class ControlPlaneHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self) -> None:
        try:
            super().handle()
        except (ConnectionError, OSError):
            return

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress default stderr HTTP access noise; structured logs are emitted via stdout/SSE.
        return

    @property
    def coordinator(self) -> ControlPlaneCoordinator:
        return self.server.coordinator  # type: ignore[attr-defined]

    @property
    def bound_port(self) -> int:
        return int(self.server.server_address[1])

    def _send_json(self, status: int, payload: Any, etag: str | None = None) -> None:
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length") or "0"
        length = int(raw_len)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    def _drain_body(self) -> None:
        raw_len = self.headers.get("Content-Length") or "0"
        length = int(raw_len)
        if length > 0:
            self.rfile.read(length)

    def _require_csrf(self) -> bool:
        ok, reason = validate_csrf_headers(self.headers, self.bound_port)
        if not ok:
            self._drain_body()
            self.close_connection = True
            self._send_json(HTTPStatus.FORBIDDEN, {"error": reason})
            return False
        return True

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/":
            self._send_html(render_control_plane_html())
            return
        if path == "/api/state":
            state = self.coordinator.get_state_snapshot()
            self._send_json(
                HTTPStatus.OK,
                state,
                etag=state["configMeta"]["etag"],
            )
            return
        if path == "/api/backups":
            backups = self.coordinator.list_backups()
            self._send_json(
                HTTPStatus.OK,
                backups,
                etag=backups["providersEtag"],
            )
            return
        if path == "/api/usage":
            parsed_q = parse_qs(urlparse(self.path).query)
            date_str = (parsed_q.get("date") or [None])[0]
            usage = self.coordinator.get_daily_usage(date_str=date_str)
            self._send_json(HTTPStatus.OK, usage)
            return
        if path == "/api/radar":
            radar = self.coordinator.get_radar_snapshot(refresh=False)
            self._send_json(HTTPStatus.OK, radar, etag=radar["providersEtag"])
            return
        if path == "/api/events":
            self._handle_sse()
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        sub_queue, history = self.coordinator.subscribe_sse()
        try:
            for item in history[-20:]:
                self._write_sse_frame(item)
            while True:
                try:
                    item = sub_queue.get(timeout=15)
                    self._write_sse_frame(item)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.coordinator.unsubscribe_sse(sub_queue)

    def _write_sse_frame(self, item: dict[str, Any]) -> None:
        ev_name = item.get("event", "message")
        data_str = json.dumps(item.get("data", {}), ensure_ascii=False)
        frame = f"event: {ev_name}\ndata: {data_str}\n\n".encode("utf-8")
        self.wfile.write(frame)
        self.wfile.flush()

    def do_POST(self) -> None:
        if not self._require_csrf():
            return
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/plan":
                self._drain_body()
                report = self.coordinator.trigger_cycle(dry_run=True, trigger_source="web_plan")
                self._send_json(HTTPStatus.OK, report.to_dict())
                return
            if path == "/api/run":
                self._drain_body()
                report = self.coordinator.trigger_cycle(dry_run=False, trigger_source="web_manual")
                self._send_json(HTTPStatus.OK, report.to_dict())
                return
            if path == "/api/rollback":
                body = self._read_json_body()
                backup_name = str(body.get("backupName") or "")
                expected_etag = self.headers.get("If-Match") or body.get("ifMatch")
                result = self.coordinator.rollback_backup(backup_name, expected_etag=expected_etag)
                self._send_json(HTTPStatus.OK, result)
                return
            if path == "/api/usage/refresh-pricing":
                body = self._read_json_body()
                date_str = str(body["date"]) if body.get("date") else None
                usage = self.coordinator.get_daily_usage(date_str=date_str, refresh_official=True)
                self._send_json(HTTPStatus.OK, usage)
                return
            if path == "/api/radar/refresh":
                self._drain_body()
                radar = self.coordinator.get_radar_snapshot(refresh=True)
                self._send_json(HTTPStatus.OK, radar, etag=radar["providersEtag"])
                return
            if path == "/api/radar/connect":
                body = self._read_json_body()
                expected_etag = self.headers.get("If-Match") or body.get("ifMatch")
                radar = self.coordinator.connect_radar_provider(body, expected_etag=expected_etag)
                self._send_json(HTTPStatus.OK, radar, etag=radar["providersEtag"])
                return
            if path == "/api/radar/probe":
                body = self._read_json_body()
                res = self.coordinator.probe_radar_target(body)
                self._send_json(HTTPStatus.OK, res)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except DebounceError as exc:
            self._send_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                {"error": str(exc), "remainingSeconds": round(exc.remaining_seconds, 1)},
            )
        except ConflictError as exc:
            self._send_json(HTTPStatus.PRECONDITION_FAILED, {"error": str(exc)})
        except FileNotFoundError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_PUT(self) -> None:
        if not self._require_csrf():
            return
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/config":
                body = self._read_json_body()
                expected_etag = self.headers.get("If-Match") or body.pop("ifMatch", None)
                state = self.coordinator.update_config(body, expected_etag=expected_etag)
                self._send_json(HTTPStatus.OK, state, etag=state["configMeta"]["etag"])
                return
            if path == "/api/group/order":
                body = self._read_json_body()
                expected_etag = self.headers.get("If-Match") or body.get("ifMatch")
                members = body.get("members") or []
                parsed_q = parse_qs(urlparse(self.path).query)
                group_id = body.get("groupId") or (parsed_q.get("groupId") or [None])[0]
                result = self.coordinator.set_manual_order(
                    members, expected_etag=expected_etag, group_id=group_id
                )
                self._send_json(HTTPStatus.OK, result, etag=result.get("providersEtag"))
                return
            if path == "/api/usage/pricing":
                body = self._read_json_body()
                usage = self.coordinator.upsert_usage_pricing(body)
                self._send_json(HTTPStatus.OK, usage)
                return
            if path == "/api/capability/scores":
                body = self._read_json_body()
                state = self.coordinator.update_manual_scores(body)
                self._send_json(HTTPStatus.OK, state)
                return
            if path == "/api/radar/card-status":
                body = self._read_json_body()
                radar = self.coordinator.update_radar_card_status(body)
                self._send_json(HTTPStatus.OK, radar, etag=radar["providersEtag"])
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except ConflictError as exc:
            self._send_json(HTTPStatus.PRECONDITION_FAILED, {"error": str(exc)})
        except FileNotFoundError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_DELETE(self) -> None:
        if not self._require_csrf():
            return
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/group/order":
                self._drain_body()
                parsed_q = parse_qs(urlparse(self.path).query)
                group_id = (parsed_q.get("groupId") or [None])[0]
                state = self.coordinator.unlock_manual_order(group_id=group_id)
                self._send_json(HTTPStatus.OK, state)
                return
            if path == "/api/radar/provider":
                parsed_q = parse_qs(urlparse(self.path).query)
                provider_id = (parsed_q.get("providerId") or [None])[0]
                if not provider_id:
                    body = self._read_json_body()
                    provider_id = str(body.get("providerId") or "")
                else:
                    self._drain_body()
                expected_etag = self.headers.get("If-Match")
                radar = self.coordinator.remove_radar_provider(
                    str(provider_id or ""), expected_etag=expected_etag
                )
                self._send_json(HTTPStatus.OK, radar, etag=radar["providersEtag"])
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except ConflictError as exc:
            self._send_json(HTTPStatus.PRECONDITION_FAILED, {"error": str(exc)})
        except FileNotFoundError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})


def create_web_server(
    coordinator: ControlPlaneCoordinator,
    host: str | None = None,
    port: int | None = None,
) -> ControlPlaneHTTPServer:
    cfg = coordinator.config
    bind_host = host if host is not None else cfg.web.host
    bind_port = port if port is not None else cfg.web.port
    if not is_loopback_host(bind_host):
        raise ValueError(f"Refusing to bind non-loopback host: {bind_host}")
    return ControlPlaneHTTPServer((bind_host, bind_port), coordinator)

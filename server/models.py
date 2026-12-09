"""Protocol data structures aligned with Gallop.MsgPack schemas."""

from __future__ import annotations

import time
from typing import Any


def build_data_header(
    viewer_id: int,
    sid: str,
    resource_version: str,
    result_code: int = 1,
    error_message: str = "",
) -> dict[str, Any]:
    return {
        "viewer_id": viewer_id,
        "sid": sid,
        "servertime": int(time.time()),
        "result_code": result_code,
        "error_message": error_message,
        "notifications": None,
        "server_list": None,
        "store_url": "",
        "service_preparation_message": "",
        "resource_version": resource_version,
        "nonce": "",
        "account_deletion_cancellation_period": "",
    }


def wrap_response(
    viewer_id: int,
    sid: str,
    resource_version: str,
    data: dict[str, Any],
    result_code: int = 1,
    error_message: str = "",
) -> dict[str, Any]:
    return {
        "response_code": 1,
        "data_headers": build_data_header(
            viewer_id=viewer_id,
            sid=sid,
            resource_version=resource_version,
            result_code=result_code,
            error_message=error_message,
        ),
        "data": data,
    }

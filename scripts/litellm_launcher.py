"""Start the LiteLLM proxy using the OS certificate store for outbound TLS verification.

Corporate TLS inspection (e.g. Sophos) re-signs traffic to GitHub Copilot with a
root CA that exists only in the OS trust store, not in certifi's bundle.

The OS store reaches LiteLLM's outbound clients through SSL_CERT_FILE. It is not
injected with truststore.inject_into_ssl(): that patches ssl.SSLContext process-wide,
and uvicorn's server-side TLS then resets every HTTPS request.
"""

import os
import ssl
import sys
import tempfile
from pathlib import Path

import certifi

CA_BUNDLE_FILE = Path(tempfile.gettempdir()) / "claude-code-proxy-ca-bundle.pem"


def _windows_ca_pem_bundle() -> str:
    """Return certifi's bundle followed by the Windows ROOT and CA certificates as PEM."""
    pems = [Path(certifi.where()).read_text(encoding="utf-8")]
    for store in ("ROOT", "CA"):
        for der, encoding, _trust in ssl.enum_certificates(store):
            if encoding == "x509_asn":
                pems.append(ssl.DER_cert_to_PEM_cert(der))
    return "".join(pems)


if sys.platform == "win32":
    CA_BUNDLE_FILE.write_text(_windows_ca_pem_bundle(), encoding="utf-8")
    os.environ["SSL_CERT_FILE"] = str(CA_BUNDLE_FILE)

from litellm import run_server  # noqa: E402
from litellm.proxy.proxy_cli import ProxyInitializationHelpers  # noqa: E402

_os_kill = os.kill


def _windows_kill(pid, sig):
    """os.kill replacement where signal 0 is a POSIX-style liveness probe.

    On Windows os.kill(pid, 0) sends CTRL_C_EVENT to the whole console, so LiteLLM's
    Prisma engine watcher (which polls os.kill(engine_pid, 0)) shuts down the proxy.
    """
    if sig != 0:
        return _os_kill(pid, sig)

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    process_query_limited_information = 0x1000
    error_access_denied = 5
    still_active = 259

    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        if ctypes.get_last_error() == error_access_denied:
            raise PermissionError(f"Access denied to process {pid}")
        raise ProcessLookupError(f"No such process: {pid}")
    try:
        exit_code = wintypes.DWORD()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) and exit_code.value != still_active:
            raise ProcessLookupError(f"Process {pid} has exited")
    finally:
        kernel32.CloseHandle(handle)


if sys.platform == "win32":
    # The Proactor loop closes the listening socket on accept errors (WinError 64); use the selector loop.
    ProxyInitializationHelpers.get_loop_type = staticmethod(lambda: "asyncio:SelectorEventLoop")
    os.kill = _windows_kill

if __name__ == "__main__":
    sys.exit(run_server())

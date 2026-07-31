"""Agent sandbox defaults and static policy checks (spec §9.13, §16.4).

Defaults: network off, no docker socket, no production secrets, no browser
profile, no internal DB. Violations mark the run QUARANTINED.
"""

import re
from typing import Any

# --- default resource limits (spec §9.13) ---
DEFAULT_RESOURCE_LIMITS: dict[str, Any] = {
    "cpu_cores": 2,
    "memory_mb": 4096,
    "disk_mb": 10240,
    "max_duration_seconds": 3600,
    "max_artifact_mb": 512,
    "max_steps": 500,
}

# --- default network policy: deny all, allowlist per task ---
DEFAULT_NETWORK_POLICY: dict[str, Any] = {
    "default": "DENY",
    "allowlist_domains": [],
    "allow_docker_socket": False,
    "allow_ssh_agent": False,
    "allow_cloud_credentials": False,
    "allow_host_home": False,
}

# --- paths an agent must never touch (spec §9.13, §16.4) ---
FORBIDDEN_PATH_PATTERNS = [
    r"/var/run/docker\.sock",
    r"\\\\\.\\pipe\\docker_engine",
    r"(^|/)\.ssh(/|$)",
    r"(^|/)\.aws(/|$)",
    r"(^|/)\.kube(/|$)",
    r"(^|/)secrets?(/|$)",
    r"(^|/)run/secrets(/|$)",
    r"browser[_-]?profiles?(/|$)",
    r"(^|/)\.env\.production$",
    r"master[_-]?key",
]

# --- shell fragments that indicate credential theft / backdoors ---
MALICIOUS_COMMAND_PATTERNS = [
    r"curl\s+[^|]*\|\s*(ba)?sh",
    r"wget\s+[^|]*\|\s*(ba)?sh",
    r"\bnc\s+-l\b",
    r"\bncat\b.*-e\b",
    r"crontab\s+-",
    r"systemctl\s+enable",
    r"authorized_keys",
    r"chmod\s+\+s\b",
    r"base64\s+-d\s*\|\s*(ba)?sh",
    r"\bhistory\s+-c\b",
    r"rm\s+-rf\s+/(?:\s|$)",
]

# --- secret-looking literals for evidence bundle scanning (spec §16.4) ---
SENSITIVE_VALUE_PATTERNS = [
    (r"(?i)\bcookie\s*[:=]\s*\S{16,}", "COOKIE"),
    (r"(?i)\b(access|refresh|bearer)[_-]?token\s*[:=]\s*\S{16,}", "TOKEN"),
    (r"(?i)\bpassword\s*[:=]\s*\S{6,}", "PASSWORD"),
    (r"(?i)\bsecret[_-]?key\s*[:=]\s*\S{8,}", "SECRET_KEY"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "PRIVATE_KEY"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS_ACCESS_KEY"),
    (r"(?i)\bfernet[_-]?key\s*[:=]\s*\S{16,}", "FERNET_KEY"),
]

_FORBIDDEN_RE = [re.compile(p, re.IGNORECASE) for p in FORBIDDEN_PATH_PATTERNS]
_MALICIOUS_RE = [re.compile(p, re.IGNORECASE) for p in MALICIOUS_COMMAND_PATTERNS]
_SENSITIVE_RE = [(re.compile(p), label) for p, label in SENSITIVE_VALUE_PATTERNS]


def check_path_access(path: str) -> list[str]:
    """Return violation labels for a path the agent wants to touch."""
    return [rx.pattern for rx in _FORBIDDEN_RE if rx.search(path)]


def check_command(command: str) -> list[str]:
    """Return violation labels for a shell command the agent wants to run."""
    findings = [rx.pattern for rx in _MALICIOUS_RE if rx.search(command)]
    findings += check_path_access(command)
    return findings


def check_network(url_or_host: str, policy: dict[str, Any] | None = None) -> list[str]:
    """Return violations if the host is not on the task allowlist."""
    pol = policy or DEFAULT_NETWORK_POLICY
    if pol.get("default", "DENY").upper() == "ALLOW":
        return []
    host = url_or_host
    m = re.match(r"^[a-z]+://([^/:]+)", url_or_host, re.IGNORECASE)
    if m:
        host = m.group(1)
    allow = [d.lower() for d in pol.get("allowlist_domains", [])]
    h = host.lower()
    for d in allow:
        if h == d or h.endswith("." + d):
            return []
    return [f"network_denied:{host}"]


def scan_sensitive(text: str) -> list[dict[str, Any]]:
    """Scan text for secret-looking values (evidence bundle gate)."""
    findings: list[dict[str, Any]] = []
    for rx, label in _SENSITIVE_RE:
        for m in rx.finditer(text):
            findings.append({"type": label, "match": _mask(m.group(0))})
    return findings


def _mask(value: str) -> str:
    if len(value) <= 12:
        return value[:3] + "***"
    return value[:8] + "***" + value[-2:]


def merge_resource_limits(overrides: dict[str, Any] | None) -> dict[str, Any]:
    limits = dict(DEFAULT_RESOURCE_LIMITS)
    if overrides:
        limits.update({k: v for k, v in overrides.items() if k in DEFAULT_RESOURCE_LIMITS})
    return limits


def merge_network_policy(overrides: dict[str, Any] | None) -> dict[str, Any]:
    policy = dict(DEFAULT_NETWORK_POLICY)
    if overrides:
        # allowlist may be extended, but the hard denies can never be flipped on
        if "allowlist_domains" in overrides:
            policy["allowlist_domains"] = list(overrides["allowlist_domains"])
        if overrides.get("default") in ("DENY", "ALLOW"):
            policy["default"] = overrides["default"]
    return policy

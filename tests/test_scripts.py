"""The host scripts, run against fake podman, claude and curl: failures must be recorded and notified."""
import os
import shlex
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

FAKE_PODMAN = r"""#!/usr/bin/env bash
echo "podman $*" >> "$LOG"
[ "${PODMAN_FAIL:-}" = 1 ] && exit 1
case "$*" in
  cp\ *) [ "${PODMAN_CP_FAIL:-}" = 1 ] && exit 1; printf sqlite > "$3" ;;
  *--due*) printf '2026-W20\n2026-10\n' ;;
  *--ungraded*) echo "${UNGRADED:-}" ;;
  *--judge-prompt*) echo "JUDGE ${@: -1}" ;;
  *--store-grade*) echo "stdin: $(cat)" >> "$LOG" ;;
  *--exists*) exit 1 ;;
  *--prompt*) echo "PROMPT ${@: -1}" ;;
  *polestar.freshness*) echo "${FRESH_AGE:-60}" ;;
  *"python -c"*"alerts"*) echo "${STALE_H:-6}" ;;
  *"python -c"*"enabled"*) [ "${REPORT_OFF:-}" = 1 ] && echo False || echo True ;;
  *"python -c"*"config"*) echo sonnet ;;
  *--failed*|*--store*) echo "stdin: $(cat)" >> "$LOG" ;;
esac
"""
FAKE_CLAUDE = r"""#!/usr/bin/env bash
in="$(cat)"
[ "${CLAUDE_FAIL:-}" = 1 ] && exit 1
[ -n "${CLAUDE_FAIL_ID:-}" ] && [[ "$in" == *"$CLAUDE_FAIL_ID"* ]] && exit 1
if [[ "$in" == JUDGE* ]]; then
  [ "${JUDGE_FAIL:-}" = 1 ] && exit 1
  echo '{"score": 7, "reason": "Sharp."}'; exit 0
fi
[ "${CLAUDE_EMPTY:-}" = 1 ] && exit 0
echo "## A week"
"""
FAKE_CURL = r"""#!/usr/bin/env bash
echo "curl $*" >> "$LOG"
"""
FAKE_SYSTEMCTL = r"""#!/usr/bin/env bash
[[ "$*" == *" show "* ]] && printf '%s\n' "${SYSTEMCTL_ENV:-}" || true
"""
FAKE_IP = r"""#!/usr/bin/env bash
echo "ip $*" >> "$LOG"
printf '%s\n' "${IP_ADDRS:-}"
"""


@pytest.fixture
def env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in (
        ("podman", FAKE_PODMAN), ("claude", FAKE_CLAUDE), ("curl", FAKE_CURL),
        ("systemctl", FAKE_SYSTEMCTL), ("ip", FAKE_IP),
        ("git", "#!/bin/sh\n"), ("podman-compose", "#!/bin/sh\n"), ("sleep", "#!/bin/sh\n"),
    ):
        (bindir / name).write_text(body)
        (bindir / name).chmod(stat.S_IRWXU)
    log = tmp_path / "calls.log"
    base = {"PATH": f"{bindir}:{os.environ['PATH']}", "HOME": str(tmp_path), "LOG": str(log), "CLAUDE_BIN": str(bindir / "claude")}

    def run(script, *args, **extra):
        cmd = script if isinstance(script, list) else ["bash", str(ROOT / "deploy" / script), *args]
        r = subprocess.run(cmd, env={**base, **extra}, capture_output=True, text=True)
        return r, (log.read_text() if log.exists() else "")
    return run


def test_report_success_stores_and_does_not_notify(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic")
    assert r.returncode == 0
    assert "--store 2026-W20" in log and "--store 2026-10" in log and "curl" not in log and "--failed" not in log


def test_each_stored_report_is_graded(env):
    r, log = env("report.sh")
    assert r.returncode == 0
    assert "--store-grade 2026-W20" in log and "--store-grade 2026-10" in log and '"score": 7' in log
    assert log.index("--store 2026-W20") < log.index("--store-grade 2026-W20")


def test_a_grading_failure_keeps_the_report_and_is_not_notified(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic", JUDGE_FAIL="1")
    assert r.returncode == 0 and "--store 2026-W20" in log and "--store-grade" not in log
    assert "could not grade 2026-W20" in r.stderr and "curl" not in log and "--failed" not in log


def test_ungraded_reports_are_graded_on_the_daily_run(env):
    r, log = env("report.sh", UNGRADED="2026-W18")
    assert r.returncode == 0 and "--store-grade 2026-W18" in log


def test_one_period_failing_does_not_stop_the_others(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic", CLAUDE_FAIL_ID="2026-W20")
    assert r.returncode == 1
    assert "--failed 2026-W20" in log and "--store 2026-10" in log and "--store 2026-W20" not in log


def test_a_given_period_id_runs_only_that_one(env):
    r, log = env("report.sh", "2026-Q3")
    assert r.returncode == 0 and "--store 2026-Q3" in log and "--due" not in log


def test_glob_and_space_ids_are_not_expanded(env):
    r, log = env("report.sh", "* ?")
    assert r.returncode == 0 and "--store * ? " in log and "app.py" not in log
    r, log = env("report.sh", UNGRADED="* ?")
    assert r.returncode == 0 and "--store-grade * ?" in log and "app.py" not in log


def test_disabled_integration_skips_claude_and_stays_quiet(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic", REPORT_OFF="1", CLAUDE_FAIL="1")
    assert r.returncode == 0 and "disabled" in r.stdout
    assert "--store" not in log and "--failed" not in log and "curl" not in log


def test_claude_failure_is_recorded_and_notified(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic", CLAUDE_FAIL="1")
    assert r.returncode == 1
    assert "--failed 2026-W20" in log and "failed while asking Claude" in log
    assert "curl" in log and "https://ntfy.test/topic" in log and "Title: Polestar report failed" in log
    assert "--store" not in log
    assert "failed while asking Claude" in r.stderr


def test_empty_answer_counts_as_a_failure(env):
    r, log = env("report.sh", CLAUDE_EMPTY="1")
    assert r.returncode == 1 and "(it was empty)" in log and "--store" not in log


def test_without_a_notify_url_the_failure_is_only_recorded(env):
    r, log = env("report.sh", CLAUDE_FAIL="1")
    assert r.returncode == 1 and "--failed 2026-W20" in log and "curl" not in log


def test_container_down_notifies_even_though_it_cannot_record(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic", PODMAN_FAIL="1")
    assert r.returncode != 0
    assert "reading the config" in log and "curl" in log and "--failed" not in log


def test_a_notification_never_carries_database_content(env):
    r, log = env("report.sh", NOTIFY_URL="https://ntfy.test/topic", CLAUDE_FAIL="1")
    assert all("PROMPT" not in part for part in log.split("curl")[1:])


def test_backup_failure_notifies(env, tmp_path):
    r, log = env("backup.sh", str(tmp_path / "dest"), NOTIFY_URL="https://ntfy.test/topic", PODMAN_FAIL="1")
    assert r.returncode != 0 and "Polestar backup failed" in log and "https://ntfy.test/topic" in log


def test_backup_cp_failure_cleans_up_and_notifies(env, tmp_path):
    r, log = env("backup.sh", str(tmp_path / "dest"), NOTIFY_URL="https://ntfy.test/topic", PODMAN_CP_FAIL="1")
    assert r.returncode != 0 and log.count("Title: Polestar backup failed") == 1 and "rm -f /tmp/backup.db" in log


def test_backup_hardens_temp_db_and_handles_spaces_in_dest(env, tmp_path):
    dest = tmp_path / "my backups"
    dest.mkdir()
    for i in (1, 2, 3):
        p = dest / f"telemetry-2020010{i}-0000.db.gz"
        p.write_bytes(b"old")
        os.utime(p, (1000 + i, 1000 + i))
    r, log = env("backup.sh", str(dest), KEEP="2")
    kept = sorted(p.name for p in dest.glob("telemetry-*.db.gz"))
    assert r.returncode == 0 and "(2 kept)" in r.stdout
    assert len(kept) == 2 and kept[0] == "telemetry-20200103-0000.db.gz"
    assert "os.umask(0o077)" in log and "s.close()" in log and "d.close()" in log and "rm -f /tmp/backup.db" in log


HB = "https://hc.test/uuid"


def curls(log):
    return [line for line in log.splitlines() if line.startswith("curl")]


def test_fresh_data_pings_the_heartbeat_and_nothing_else(env):
    r, log = env("freshness.sh", HEARTBEAT_URL=HB, NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE="600")
    assert r.returncode == 0 and len(curls(log)) == 1 and HB in curls(log)[0] and "/fail" not in log


def test_stale_data_notifies_once_and_signals_failure(env):
    kw = dict(HEARTBEAT_URL=HB, NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE=str(7 * 3600))
    r, log = env("freshness.sh", **kw)
    assert "Title: Polestar data is stale" in log and "7 h (limit 6 h)" in log and f"{HB}/fail" in log
    r, log = env("freshness.sh", **kw)                       # still stale: the fail ping repeats, the notification does not
    assert log.count("Title: Polestar data is stale") == 1 and log.count(f"{HB}/fail") == 2


def test_recovery_is_announced_once(env):
    env("freshness.sh", NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE=str(7 * 3600))
    r, log = env("freshness.sh", HEARTBEAT_URL=HB, NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE="60")
    assert "Title: Polestar data is flowing again" in log
    r, log = env("freshness.sh", HEARTBEAT_URL=HB, NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE="60")
    assert log.count("flowing again") == 1                   # the log is cumulative: still only the first announcement


def test_the_limit_comes_from_the_config(env):
    r, log = env("freshness.sh", NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE=str(3 * 3600), STALE_H="2")
    assert "Polestar data is stale" in log and "(limit 2 h)" in log


def test_unreachable_collector_counts_as_stale(env):
    r, log = env("freshness.sh", HEARTBEAT_URL=HB, NOTIFY_URL="https://ntfy.test/topic", PODMAN_FAIL="1")
    assert "cannot be reached" in log and f"{HB}/fail" in log


def test_before_the_first_poll_nothing_happens(env):
    r, log = env("freshness.sh", HEARTBEAT_URL=HB, NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE="none")
    assert r.returncode == 0 and not curls(log)


def test_without_a_heartbeat_url_only_the_local_alert_remains(env):
    r, log = env("freshness.sh", NOTIFY_URL="https://ntfy.test/topic", FRESH_AGE=str(9 * 3600))
    assert "ntfy.test" in log and "hc.test" not in log


@pytest.mark.parametrize("systemd_env,expected", [
    ("BIND_ADDR=127.0.0.1 BIND_ADDR=100.64.0.5", "http://100.64.0.5:8501/_stcore/health"),
    ("BIND_ADDR=0.0.0.0", "http://127.0.0.1:8501/_stcore/health"),
    ("BIND_ADDR=::", "http://[::1]:8501/_stcore/health"),
    ("BIND_ADDR=fd7a:115c:a1e0::5", "http://[fd7a:115c:a1e0::5]:8501/_stcore/health"),
    ("", "http://127.0.0.1:8501/_stcore/health"),
])
def test_update_sh_resolves_bind_addr(env, tmp_path, systemd_env, expected):
    (tmp_path / "deploy").mkdir()
    script = tmp_path / "deploy" / "update.sh"
    script.write_text((ROOT / "deploy" / "update.sh").read_text())
    (tmp_path / "config.toml").touch()
    (tmp_path / ".env").touch()
    r, log = env(script, SKIP_TESTS="1", SYSTEMCTL_ENV=systemd_env)
    assert r.returncode == 0 and curls(log) == [f"curl -fsS {expected}"]


def test_service_exec_start_pre_bind_addr(env):
    cmd = next(
        shlex.split(line.split("=", 1)[1])
        for line in (ROOT / "deploy" / "polestar-telemetry.service").read_text().splitlines()
        if line.startswith("ExecStartPre=")
    )
    for wildcard in ("0.0.0.0", "::"):
        r, log = env(cmd, BIND_ADDR=wildcard)
        assert r.returncode == 0 and log == ""
    r, _ = env(cmd, BIND_ADDR="10.0.0.1", IP_ADDRS="2: eth0    inet 10a0b0c1/24 scope global eth0")
    assert r.returncode == 1 and "10.0.0.1 not up" in r.stderr
    r, _ = env(cmd, BIND_ADDR="10.0.0.1", IP_ADDRS="2: eth0    inet 10.0.0.1/24 scope global eth0")
    assert r.returncode == 0
    r, log = env(cmd, BIND_ADDR="fd7a:115c:a1e0::5", IP_ADDRS="2: tailscale0    inet6 fd7a:115c:a1e0::5/128 scope global")
    assert r.returncode == 0 and "ip -o addr show" in log and "-4" not in log

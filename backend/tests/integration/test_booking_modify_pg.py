"""Changing a booking, against a real PostgreSQL with the project's own schema.

Runs the real service code through the real migrations. Same safety rules as
test_booking_concurrency_pg.py: skipped unless SEATBOOK_TEST_DATABASE_URL is
set, only on a database whose name ends with "_test", and only inside a new
schema that is dropped at the end.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
import types
import uuid
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from backend.api.routes.operations import fetch_operation_status
from backend.schemas.booking import CreateBookingRequest, ModifyBookingRequest
from backend.services import booking_service

DSN = os.getenv("SEATBOOK_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DSN, reason="SEATBOOK_TEST_DATABASE_URL not set (needs a disposable *_test database)")

VERSIONS = Path(__file__).resolve().parents[2] / "db/migrations/migrations/versions"
DAY = date.today() + timedelta(days=2)
OTHER_DAY = DAY + timedelta(days=1)
ALICE = {"tenant_id": "1", "user_id": "1", "role_name": "EMPLOYEE", "email": "alice@example.com", "full_name": "Alice"}
BOB = {"tenant_id": "1", "user_id": "2", "role_name": "EMPLOYEE", "email": "bob@example.com", "full_name": "Bob"}

SEED_SQL = """
INSERT INTO tenants (tenant_key, tenant_name) VALUES ('demo', 'Demo');
INSERT INTO app_users (tenant_id, email, full_name) VALUES
    (1, 'alice@example.com', 'Alice'), (1, 'bob@example.com', 'Bob');
INSERT INTO sites (tenant_id, site_code, site_name, city, country, timezone)
    VALUES (1, 'S1', 'Site', 'City', 'Country', 'Asia/Kolkata');
INSERT INTO buildings (tenant_id, site_id, building_code, building_name) VALUES (1, 1, 'B1', 'Building');
INSERT INTO floors (tenant_id, site_id, building_id, floor_code, floor_name) VALUES (1, 1, 1, 'F1', 'Floor');
INSERT INTO floor_layouts (tenant_id, site_id, building_id, floor_id, layout_name, layout_file_url,
                           is_published, status, published_at, effective_from)
    VALUES (1, 1, 1, 1, 'Plan', 'https://files.example.com/plan.svg', true, 'PUBLISHED',
            now() - interval '30 days', now() - interval '30 days');
INSERT INTO seats (tenant_id, site_id, building_id, floor_id, seat_code, layout_id) VALUES
    (1, 1, 1, 1, 'A-1', 1), (1, 1, 1, 1, 'A-2', 1), (1, 1, 1, 1, 'A-3', 1);
"""


def _run_migrations(cur) -> None:
    """Run every migration in order, handing its SQL to this cursor.
    uuid_generate_v4() normally comes from the uuid-ossp extension, which a
    small disposable PostgreSQL may not ship."""
    cur.execute("CREATE FUNCTION uuid_generate_v4() RETURNS uuid LANGUAGE sql AS 'SELECT gen_random_uuid()'")
    fake_alembic = types.ModuleType("alembic")
    fake_alembic.op = types.SimpleNamespace(execute=cur.execute)
    modules = {}
    with patch.dict(sys.modules, {"alembic": fake_alembic}):
        for path in VERSIONS.glob("*.py"):
            spec = importlib.util.spec_from_file_location(path.stem, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            modules[module.down_revision] = module
    previous = None
    while previous in modules:
        modules[previous].upgrade()
        previous = modules[previous].revision


@pytest.fixture
def connect():
    import psycopg2

    admin = psycopg2.connect(DSN)
    if not admin.info.dbname.endswith("_test"):
        admin.close()
        pytest.fail("Refusing to run: database name must end with '_test'")
    name = f"qa_{uuid.uuid4().hex[:12]}"
    admin.autocommit = True
    opened = []

    def _connect(lock_timeout_ms: int = 5000):
        conn = psycopg2.connect(DSN, options=f"-c search_path={name} -c lock_timeout={lock_timeout_ms}")
        opened.append(conn)
        return conn

    with admin.cursor() as cur:
        cur.execute(f'CREATE SCHEMA "{name}"')
        cur.execute(f'SET search_path TO "{name}"')
    try:
        with admin.cursor() as cur:
            _run_migrations(cur)
            cur.execute(SEED_SQL)
        yield _connect
    finally:
        for conn in opened:
            conn.close()
        with admin.cursor() as cur:
            cur.execute(f'DROP SCHEMA "{name}" CASCADE')
        admin.close()


def _book(conn, seat_id: int = 1, day: date = DAY, user: dict = ALICE, key: str | None = None):
    return booking_service.book_seat(
        conn, current_user=user, idempotency_key=key,
        payload=CreateBookingRequest(site_id=1, building_id=1, floor_id=1, seat_id=seat_id, booking_date=day),
    )


def _modify(conn, booking_id: str, seat_id: int, day: date = DAY, key: str | None = None):
    return booking_service.modify_booking(
        conn, current_user=ALICE, booking_id=booking_id, idempotency_key=key,
        payload=ModifyBookingRequest(site_id=1, building_id=1, floor_id=1, seat_id=seat_id, booking_date=day),
    )


def _rows(conn, sql: str):
    with conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    conn.rollback()
    return rows


def _active(conn) -> list[tuple]:
    return _rows(conn, "SELECT seat_id, booking_date FROM bookings WHERE booking_status = 'CONFIRMED' ORDER BY id")


def _age_ledger(conn, key: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE idempotent_operations SET updated_at = now() - interval '5 minutes' WHERE idempotency_key = %s", (key,),
        )
    conn.commit()


def _modify_while(connect, booking_id: str, other) -> tuple[list[str], list[str]]:
    """Start a change to seat 2, let it get as far as looking up the new
    seat, then run `other` against it. Returns both outcomes."""
    reached, resume = threading.Event(), threading.Event()
    real_fetch = booking_service.fetch_seat_for_booking
    modifier: list[str] = []
    rival: list[str] = []

    def _paused_fetch(conn, **kwargs):
        if threading.current_thread().name == "modifier":
            reached.set()
            resume.wait(timeout=10)
        return real_fetch(conn, **kwargs)

    def _outcome(results, call):
        conn = connect()
        try:
            call(conn)
            results.append("ok")
        except HTTPException as exc:
            results.append(exc.detail["code"])

    with patch.object(booking_service, "fetch_seat_for_booking", _paused_fetch):
        first = threading.Thread(
            name="modifier", target=_outcome,
            args=(modifier, lambda c: _modify(c, booking_id, 2, OTHER_DAY, key="change-1")),
        )
        first.start()
        assert reached.wait(timeout=10)
        second = threading.Thread(name="rival", target=_outcome, args=(rival, other))
        second.start()
        second.join(timeout=1.5)  # finishes only if nothing holds the booking
        resume.set()
        first.join(timeout=15)
        second.join(timeout=15)
    return modifier, rival


def test_cancel_during_a_change_cannot_also_succeed(connect) -> None:
    conn = connect()
    booking = _book(conn)

    def _cancel(c):
        booking_service.cancel_booking_by_id(
            c, current_user=ALICE, booking_id=booking.booking_id, cancellation_reason=None,
        )

    modifier, rival = _modify_while(connect, booking.booking_id, _cancel)

    assert modifier == ["ok"]
    assert rival == ["booking_not_mutable"]
    assert _active(conn) == [(2, OTHER_DAY)]


def test_two_changes_to_one_booking_leave_one_booking(connect) -> None:
    conn = connect()
    booking = _book(conn)
    third_day = OTHER_DAY + timedelta(days=1)

    modifier, rival = _modify_while(
        connect, booking.booking_id, lambda c: _modify(c, booking.booking_id, 3, third_day, key="change-2"),
    )

    assert sorted([*modifier, *rival]) == ["booking_not_mutable", "ok"]
    assert len(_active(conn)) == 1


def test_retrying_a_change_that_worked_returns_the_same_result(connect) -> None:
    conn = connect()
    booking = _book(conn)

    first = _modify(conn, booking.booking_id, 2, key="lost-answer")
    again = _modify(conn, booking.booking_id, 2, key="lost-answer")

    assert again.booking_id == first.booking_id
    assert _active(conn) == [(2, DAY)]


def test_an_abandoned_change_is_proven_failed_and_the_booking_is_kept(connect) -> None:
    conn = connect()
    booking = _book(conn)
    with (
        patch.object(booking_service, "fetch_seat_for_booking", side_effect=SystemExit),
        pytest.raises(SystemExit),
    ):
        _modify(conn, booking.booking_id, 2, key="crashed")
    conn.close()

    later = connect()
    _age_ledger(later, "crashed")
    status = fetch_operation_status("crashed", ALICE, later)

    assert (status.status, status.error_code) == ("FAILED", "operation_abandoned")
    assert _active(later) == [(1, DAY)]


def test_an_old_change_that_is_still_running_is_not_called_failed(connect) -> None:
    conn = connect()
    booking = _book(conn)

    def _check_status(_):
        _age_ledger(_, "change-1")
        impatient = connect(lock_timeout_ms=300)
        assert fetch_operation_status("change-1", ALICE, impatient).status == "UNKNOWN"

    _, rival = _modify_while(connect, booking.booking_id, _check_status)

    assert rival == ["ok"]


def test_a_seat_someone_is_booking_right_now_says_busy(connect) -> None:
    holder = connect()
    booking_service.acquire_booking_slot_locks(
        holder, tenant_id="1", seat_id="1", subject_id="2", booking_date=DAY,
    )

    impatient = connect(lock_timeout_ms=300)
    with pytest.raises(HTTPException) as busy:
        _book(impatient, key="busy-1")
    assert (busy.value.status_code, busy.value.detail["code"]) == (409, "seat_busy")

    holder.rollback()
    assert _book(impatient, key="busy-2").seat_id == "1"


def test_one_key_cannot_be_used_for_two_kinds_of_operation(connect) -> None:
    conn = connect()
    _book(conn, key="shared")
    with conn.cursor() as cur:
        cur.execute("UPDATE idempotent_operations SET operation_type = 'SOMETHING_ELSE' WHERE idempotency_key = 'shared'")
    conn.commit()

    with pytest.raises(HTTPException) as reused:
        _book(conn, key="shared")
    assert reused.value.detail["code"] == "idempotency_key_payload_mismatch"

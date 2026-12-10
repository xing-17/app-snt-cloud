from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from engine.util.time import ITime


class TestDefaultTimezone:
    def test_is_utc(self):
        assert ITime.default_timezone() == ZoneInfo("UTC")
        assert ITime.default_timezone().key == "UTC"


class TestResolveTimezone:
    def test_none_gives_utc(self):
        assert ITime.resolve_timezone(None).key == "UTC"

    def test_no_argument_gives_utc(self):
        assert ITime.resolve_timezone().key == "UTC"

    def test_valid_name(self):
        assert ITime.resolve_timezone("Asia/Shanghai").key == "Asia/Shanghai"

    def test_zoneinfo_is_passed_through(self):
        _tz = ZoneInfo("Europe/Paris")
        assert ITime.resolve_timezone(_tz) is _tz

    def test_unknown_name_falls_back_to_utc(self):
        assert ITime.resolve_timezone("Not/AZone").key == "UTC"

    def test_malformed_name_falls_back_to_utc(self):
        assert ITime.resolve_timezone("../etc/passwd").key == "UTC"

    def test_empty_name_falls_back_to_utc(self):
        assert ITime.resolve_timezone("").key == "UTC"

    def test_strict_raises_for_unknown_name(self):
        with pytest.raises(ZoneInfoNotFoundError):
            ITime.resolve_timezone("Not/AZone", strict=True)

    def test_strict_raises_for_malformed_name(self):
        with pytest.raises((ValueError, ZoneInfoNotFoundError)):
            ITime.resolve_timezone("../etc/passwd", strict=True)

    def test_strict_accepts_valid_name(self):
        assert ITime.resolve_timezone("Asia/Tokyo", strict=True).key == "Asia/Tokyo"

    def test_strict_with_none_gives_utc(self):
        assert ITime.resolve_timezone(None, strict=True).key == "UTC"


class TestCurrentDatetime:
    def test_is_timezone_aware_utc_by_default(self):
        _now = ITime.current_datetime()
        assert _now.tzinfo is not None
        assert _now.utcoffset() == timedelta(0)

    def test_uses_requested_timezone(self):
        _now = ITime.current_datetime("Asia/Shanghai")
        assert _now.tzinfo == ZoneInfo("Asia/Shanghai")
        assert _now.utcoffset() == timedelta(hours=8)

    def test_accepts_zoneinfo(self):
        _tz = ZoneInfo("Asia/Tokyo")
        assert ITime.current_datetime(_tz).tzinfo is _tz

    def test_invalid_name_falls_back_to_utc(self):
        assert ITime.current_datetime("Not/AZone").utcoffset() == timedelta(0)

    def test_strict_raises_for_invalid_name(self):
        with pytest.raises(ZoneInfoNotFoundError):
            ITime.current_datetime("Not/AZone", strict=True)

    def test_is_close_to_real_now(self):
        _before = datetime.now(ZoneInfo("UTC"))
        _now = ITime.current_datetime("Asia/Shanghai")
        _after = datetime.now(ZoneInfo("UTC"))
        assert _before <= _now <= _after

    def test_returns_datetime(self):
        assert isinstance(ITime.current_datetime(), datetime)

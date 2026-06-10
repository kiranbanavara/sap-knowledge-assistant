"""
Tests for VCAP_SERVICES credential parsing (Cloud Foundry service bindings).
No network, no API keys — pure parsing logic.
"""

import json

from src.config import Settings, apply_vcap_credentials, hana_credentials_from_vcap


def _vcap(payload: dict) -> str:
    return json.dumps(payload)


class TestHanaCredentialsFromVcap:
    def test_hana_schema_binding(self):
        raw = _vcap({
            "hana": [{
                "name": "sap-kb-db",
                "tags": ["hana", "database"],
                "credentials": {
                    "host": "abc.hna1.prod-us10.hanacloud.ondemand.com",
                    "port": "443",
                    "user": "TECH_USER_1",
                    "password": "secret",
                    "schema": "TECH_SCHEMA_1",
                },
            }]
        })
        creds = hana_credentials_from_vcap(raw)
        assert creds == {
            "hana_host": "abc.hna1.prod-us10.hanacloud.ondemand.com",
            "hana_port": 443,
            "hana_user": "TECH_USER_1",
            "hana_password": "secret",
        }

    def test_user_provided_service_matched_by_name(self):
        raw = _vcap({
            "user-provided": [{
                "name": "hana-db-creds",
                "tags": [],
                "credentials": {
                    "host": "abc.hanacloud.ondemand.com",
                    "port": 443,
                    "user": "DBADMIN",
                    "password": "secret",
                },
            }]
        })
        creds = hana_credentials_from_vcap(raw)
        assert creds is not None
        assert creds["hana_user"] == "DBADMIN"
        assert creds["hana_port"] == 443

    def test_hana_cloud_admin_binding_without_db_user_is_skipped(self):
        # The hana-cloud (instance manager) binding has host + uaa but no DB user.
        raw = _vcap({
            "hana-cloud": [{
                "name": "sap-kb-hana",
                "tags": ["hana"],
                "credentials": {
                    "host": "abc.hanacloud.ondemand.com",
                    "port": "443",
                    "uaa": {"clientid": "sb-x", "clientsecret": "y"},
                },
            }]
        })
        assert hana_credentials_from_vcap(raw) is None

    def test_non_hana_services_ignored(self):
        raw = _vcap({
            "postgresql": [{
                "name": "some-db",
                "tags": ["sql"],
                "credentials": {"host": "h", "user": "u", "password": "p"},
            }]
        })
        assert hana_credentials_from_vcap(raw) is None

    def test_missing_or_malformed_vcap(self):
        assert hana_credentials_from_vcap(None) is None
        assert hana_credentials_from_vcap("") is None
        assert hana_credentials_from_vcap("not json{") is None
        assert hana_credentials_from_vcap(_vcap({})) is None
        assert hana_credentials_from_vcap(json.dumps([1, 2])) is None


class TestApplyVcapCredentials:
    def _binding(self) -> str:
        return _vcap({
            "user-provided": [{
                "name": "hana-db-creds",
                "credentials": {
                    "host": "from-vcap.hanacloud.ondemand.com",
                    "port": "443",
                    "user": "VCAP_USER",
                    "password": "vcap-secret",
                },
            }]
        })

    def test_fills_empty_hana_settings(self, monkeypatch):
        monkeypatch.setenv("VCAP_SERVICES", self._binding())
        s = Settings(_env_file=None)
        assert s.hana_host == ""
        apply_vcap_credentials(s)
        assert s.hana_host == "from-vcap.hanacloud.ondemand.com"
        assert s.hana_user == "VCAP_USER"
        assert s.hana_password == "vcap-secret"

    def test_explicit_settings_win_over_binding(self, monkeypatch):
        monkeypatch.setenv("VCAP_SERVICES", self._binding())
        s = Settings(_env_file=None, hana_host="explicit.host", hana_user="ME")
        apply_vcap_credentials(s)
        assert s.hana_host == "explicit.host"
        assert s.hana_user == "ME"

    def test_no_vcap_leaves_settings_untouched(self, monkeypatch):
        monkeypatch.delenv("VCAP_SERVICES", raising=False)
        s = Settings(_env_file=None)
        apply_vcap_credentials(s)
        assert s.hana_host == ""

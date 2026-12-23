# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import _, api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

PREFIX = "contract_netadmin_onapi."


def read_secret_from_keykeep(env, ref):
    """Resolve a secret from keykeep by reference. Returns False when absent.

    Module-level on purpose: a test can patch this function without touching
    the model class (Odoo's test harness forbids unknown attributes on the
    registry classes).
    """
    if not ref:
        return False
    Credential = env.get("keykeep.credential")
    if Credential is None:
        _logger.warning(
            "keykeep.credential is not available — cannot resolve %s.", ref
        )
        return False
    credential = Credential.sudo().search([("purpose", "=", ref)], limit=1)
    if not credential:
        credential = Credential.sudo().search([("name", "=", ref)], limit=1)
    if not credential:
        return False
    try:
        return credential._read_encrypted("key_value", system=True) or False
    except Exception:  # noqa: BLE001 - a broken secret must not crash
        _logger.warning("Could not read keykeep entry %s.", ref, exc_info=True)
        return False


class OnapiConfig(models.AbstractModel):
    """Reads the ON-API settings from ir.config_parameter and the secret from
    keykeep.

    The system parameter only ever carries the *name* of the keykeep entry;
    the secret is looked up at call time so rotation takes effect without a
    restart.
    """

    _name = "onapi.config"
    _description = "ON-API settings helper"

    # ------------------------------------------------------------------
    # Settings (system parameters)
    # ------------------------------------------------------------------
    @api.model
    def _get_param(self, key, default=False):
        return self.env["ir.config_parameter"].sudo().get_param(
            PREFIX + key, default
        )

    @api.model
    def _is_enabled(self):
        return str(self._get_param("enabled", "False")).lower() in (
            "1", "true", "yes",
        )

    @api.model
    def _get_base_url(self):
        return (self._get_param("base_url") or "").rstrip("/")

    @api.model
    def _get_version(self):
        return self._get_param("version", "2.6")

    @api.model
    def _get_credential_ref(self):
        """Name of the keykeep entry — NOT the secret."""
        return self._get_param("credential_ref") or "onapi_djdata"

    @api.model
    def _get_webhook_token_ref(self):
        return self._get_param("webhook_token_ref") or "onapi_webhook_token"

    @api.model
    def _get_timeout(self):
        try:
            return int(self._get_param("timeout", 15))
        except (TypeError, ValueError):
            return 15

    @api.model
    def _get_max_retries(self):
        try:
            return int(self._get_param("max_retries", 8))
        except (TypeError, ValueError):
            return 8

    # ------------------------------------------------------------------
    # Secrets (keykeep)
    # ------------------------------------------------------------------
    @api.model
    def _get_secret(self, ref=None):
        """Resolve a secret by keykeep reference.

        Supports two keykeep shapes so the lookup works whether the entry is
        keyed by `purpose` (as partner_foretagssok does) or by name.
        Returns False when keykeep is unavailable — callers must handle that.
        """
        ref = ref or self._get_credential_ref()
        return read_secret_from_keykeep(self.env, ref)

    @api.model
    def _require_secret(self, ref=None):
        secret = self._get_secret(ref)
        if not secret:
            raise UserError(_(
                "No ON-API secret found. Add a keykeep credential with "
                "purpose %s (the system parameter carries only the name)."
            ) % (ref or self._get_credential_ref()))
        return secret

    # ------------------------------------------------------------------
    # Validated settings bundle
    # ------------------------------------------------------------------
    @api.model
    def _settings(self):
        return {
            "enabled": self._is_enabled(),
            "base_url": self._get_base_url(),
            "version": self._get_version(),
            "timeout": self._get_timeout(),
            "max_retries": self._get_max_retries(),
            "credential_ref": self._get_credential_ref(),
            "webhook_token_ref": self._get_webhook_token_ref(),
        }

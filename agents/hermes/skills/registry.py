#!/usr/bin/env python3
"""Authoritative Native Skills Registry for Marcus Phase 6A.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Distinguishes genuinely executable skills from informational, external,
and unavailable skills, enforces permissions.yaml and trust declarations,
and reuses existing MARCUS Phase 1-5 engines without duplicating logic.
"""

import os
import re

VALID_SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,63}$")
VALID_AVAILABILITY = ("EXECUTABLE", "INFORMATIONAL", "EXTERNAL", "UNAVAILABLE")
VALID_TRUST_LEVELS = ("BUILTIN", "TRUSTED_THIRD_PARTY", "UNTRUSTED_THIRD_PARTY")


class SkillError(RuntimeError):
    """Raised when skill registration, validation, or execution fails."""


class SkillSpec(object):
    """Canonical specification for a MARCUS trading or research skill."""

    def __init__(
        self,
        skill_id,
        name,
        description,
        category="General",
        version="1.0.0",
        required_inputs=None,
        output_schema=None,
        dependencies=None,
        required_permissions=None,
        availability="EXECUTABLE",
        trust_level="BUILTIN",
        handler=None,
        docs_ref="",
        test_ref="",
    ):
        sid = str(skill_id or "").strip()
        if not VALID_SKILL_ID_RE.match(sid):
            raise ValueError(
                "Invalid skill_id {0!r}: must match ^[a-z0-9][a-z0-9-]{{1,63}}$".format(skill_id)
            )
        if availability not in VALID_AVAILABILITY:
            raise ValueError("Invalid availability {0!r} for {1}".format(availability, sid))
        if trust_level not in VALID_TRUST_LEVELS:
            raise ValueError("Invalid trust_level {0!r} for {1}".format(trust_level, sid))
        if availability == "EXECUTABLE" and handler is not None and not callable(handler):
            raise TypeError("Handler for {0} must be callable".format(sid))

        self.skill_id = sid
        self.name = str(name)
        self.description = str(description)
        self.category = str(category)
        self.version = str(version)
        self.required_inputs = list(required_inputs or [])
        self.output_schema = dict(output_schema or {})
        self.dependencies = list(dependencies or [])
        self.required_permissions = list(required_permissions or [])
        self.availability = availability
        self.trust_level = trust_level
        self.handler = handler
        self.docs_ref = str(docs_ref)
        self.test_ref = str(test_ref)

    def effective_availability(self, repo_root=None):
        """Return truthful runtime availability (never EXECUTABLE if handler/deps missing)."""
        if self.availability in ("INFORMATIONAL", "EXTERNAL", "UNAVAILABLE"):
            return self.availability
        if self.handler is None or not callable(self.handler):
            return "UNAVAILABLE"
        if repo_root:
            for dep in self.dependencies:
                if not os.path.exists(os.path.join(repo_root, dep)):
                    return "UNAVAILABLE"
        return "EXECUTABLE"

    def to_dict(self, repo_root=None):
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "version": self.version,
            "required_inputs": list(self.required_inputs),
            "output_schema": dict(self.output_schema),
            "dependencies": list(self.dependencies),
            "required_permissions": list(self.required_permissions),
            "availability": self.effective_availability(repo_root=repo_root),
            "declared_availability": self.availability,
            "trust_level": self.trust_level,
            "has_handler": callable(self.handler),
            "handler_name": getattr(self.handler, "__name__", None) if self.handler else None,
            "docs_ref": self.docs_ref,
            "test_ref": self.test_ref,
        }


class SkillRegistry(object):
    """Authoritative registry for native MARCUS skills."""

    def __init__(self, repo_root=None):
        self.repo_root = repo_root
        self._skills = {}

    def register(self, spec):
        if not isinstance(spec, SkillSpec):
            raise TypeError("Expected SkillSpec")
        if spec.skill_id in self._skills:
            raise ValueError("Duplicate skill_id: {0}".format(spec.skill_id))
        self._skills[spec.skill_id] = spec
        return spec

    def get(self, skill_id):
        if not skill_id:
            return None
        return self._skills.get(str(skill_id).strip().lower())

    def list_skills(self, category=None, availability=None):
        items = list(self._skills.values())
        if category:
            cat_l = str(category).strip().lower()
            items = [s for s in items if s.category.lower() == cat_l]
        if availability:
            av_u = str(availability).strip().upper()
            items = [s for s in items if s.effective_availability(self.repo_root) == av_u]
        return sorted(items, key=lambda s: (s.category, s.skill_id))

    def search(self, query):
        q = str(query or "").strip().lower()
        if not q:
            return self.list_skills()
        hits = []
        for s in self._skills.values():
            hay = " ".join([s.skill_id, s.name, s.description, s.category]).lower()
            if q in hay:
                hits.append(s)
        return sorted(hits, key=lambda s: (s.category, s.skill_id))

    def check_permissions(self, spec, permissions_dict):
        if not isinstance(permissions_dict, dict):
            return False, list(spec.required_permissions) or ["permissions_unavailable"]
        raw_perms = permissions_dict.get("permissions") if "permissions" in permissions_dict else permissions_dict
        if not isinstance(raw_perms, dict):
            return False, list(spec.required_permissions) or ["permissions_malformed"]
        # Immutable safety invariants must never be violated
        if raw_perms.get("live_trading") is True or raw_perms.get("autonomous_order_execution") is True:
            return False, ["safety_invariant_violation"]
        if raw_perms.get("modify_risk_limits") is True:
            return False, ["modify_risk_limits_must_be_false"]
        missing = [req for req in spec.required_permissions if not bool(raw_perms.get(req, False))]
        return (len(missing) == 0), missing

    def run(self, skill_id, inputs=None, permissions_dict=None):
        spec = self.get(skill_id)
        if spec is None:
            return {"ok": False, "status": "NOT_FOUND", "skill_id": skill_id, "reason": "Unknown skill: {0}".format(skill_id)}

        if spec.trust_level == "UNTRUSTED_THIRD_PARTY":
            return {
                "ok": False,
                "status": "UNTRUSTED",
                "skill_id": spec.skill_id,
                "reason": "Third-party skill '{0}' lacks explicit trust approval.".format(spec.skill_id),
            }

        eff = spec.effective_availability(self.repo_root)
        if eff != "EXECUTABLE":
            return {
                "ok": False,
                "status": eff,
                "skill_id": spec.skill_id,
                "reason": "Skill '{0}' is {1} and cannot be executed directly.".format(spec.skill_id, eff),
            }

        ok_perm, missing = self.check_permissions(spec, permissions_dict)
        if not ok_perm:
            return {
                "ok": False,
                "status": "PERMISSION_DENIED",
                "skill_id": spec.skill_id,
                "reason": "Missing or invalid permissions: {0}".format(", ".join(missing)),
            }

        payload = dict(inputs or {})
        missing_inputs = [k for k in spec.required_inputs if k not in payload or payload.get(k) is None]
        if missing_inputs:
            return {
                "ok": False,
                "status": "MISSING_INPUTS",
                "skill_id": spec.skill_id,
                "reason": "Missing required inputs: {0}".format(", ".join(missing_inputs)),
            }

        result = spec.handler(payload)
        return {
            "ok": True,
            "status": "EXECUTED",
            "skill_id": spec.skill_id,
            "version": spec.version,
            "output": result,
        }

"""Who an agent's authority roots at (Slice 148, Flashy plan C-ID-2).

A delegation chain (flashyID's grant kernel) is a list of links, each
``{"iss", "sub", "scp", "res", "lim", "exp", ...}``; the root is the first link's
``iss``, and each link's ``iss`` must be the holder (``sub``) of the link above.

flashyID's SDK derives the roots a relying party trusts from each charter's
``accountableTo``. 30E Ventures' and AnalystOS's charters name the same contact
address, so that rule would give both organisations one root, and a chain rooted for
the studio would pass as AnalystOS's. Each charter now states its own root as
``x-delegationRoot`` (``org/<slug>``), and this module derives trusted roots from that
field only, never from ``accountableTo``.

This checks the root and the links' continuity, and that the leaf holder is an agent
of the same organisation. Narrowing (scope, limits, expiry) is the grant kernel's
job and is not repeated here.
"""

import re

ORG_ROOT = re.compile(r"^org/([a-z0-9][a-z0-9-]{0,62})$")
AGENT_HOLDER = re.compile(r"^agent:([a-z0-9][a-z0-9-]{0,62})/([a-z0-9][a-z0-9-]{0,62})$")


class RootError(ValueError):
    """A charter that does not state a usable root of its own."""


def delegation_root(charter):
    """The root a charter's agents' chains must start at: its ``x-delegationRoot``,
    which must be ``org/<the charter's own slug>``. Never ``accountableTo``."""
    root = charter.get("x-delegationRoot")
    slug = charter.get("slug")
    match = ORG_ROOT.match(root) if isinstance(root, str) else None
    if not match:
        raise RootError(f"charter {slug!r} states no x-delegationRoot of the form org/<slug>")
    if match.group(1) != slug:
        raise RootError(f"charter {slug!r} roots at {root}, another organisation")
    return root


def trusted_roots(charters):
    """``{slug: root}`` for the charters a relying party federates with. Two charters
    may share a contact address; they may not share a root."""
    roots = {}
    for charter in charters:
        root = delegation_root(charter)
        if root in roots.values():
            raise RootError(f"{root} is claimed by two charters")
        roots[charter["slug"]] = root
    return roots


def check_chain(chain, org, roots):
    """``None`` if the chain may act for ``org``, else a refusal code from flashyID's
    vocabulary: ``empty_chain``, ``broken_chain`` or ``untrusted_root``."""
    if not isinstance(chain, list) or not chain:
        return "empty_chain"
    for link in chain:
        if not isinstance(link, dict) or not isinstance(link.get("iss"), str) or not isinstance(link.get("sub"), str):
            return "broken_chain"
    for above, below in zip(chain, chain[1:]):
        if below["iss"] != above["sub"]:
            return "broken_chain"
    holder = AGENT_HOLDER.match(chain[-1]["sub"])
    if not holder or holder.group(1) != org:
        return "broken_chain"
    if chain[0]["iss"] != roots.get(org):
        return "untrusted_root"
    return None

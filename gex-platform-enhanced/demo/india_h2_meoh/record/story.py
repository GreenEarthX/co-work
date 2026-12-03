"""story.py — the storyboard: which recorded shots illustrate each sentence of the film brief's narration.

JML, 28 Nov 2026: narration and picture did not correspond. The film opened on the END state (S7's project list),
and only then did the producer sign in and create the projects; sentences fell on unrelated shots. The cut is now
driven by the narration:

  - The film follows the story's time: it opens on the producer signing in, and every shot of a section comes
    after the shots before it. Nothing is shown before it has happened.
  - Each sentence of the brief is a BEAT. A beat shows one or more SHOTS of the action the sentence describes.
    The sentence starts on the beat's first frame, and the beat lasts at least as long as the sentence.
  - A beat whose shot list is empty is spoken over the previous beat's picture. A beat with sentence None is a
    short silent beat (an action the story needs, with no sentence of its own).

A shot is (account, from-event, to-event[, lead]). It shows that account's own clip from the start of the from-event's
action to the end of the to-event: a hold is included in full, and a click or a typed field is followed by one
second of its result. A held from-event is approached from at most `lead` seconds before it (default 1.5; 0 where
the page reloads just before the hold, as the bank's project list does). Events are named (action prefix, element substring, occurrence from 1), as in
out/S<n>/shotlog.json. The account is named explicitly because the shotlog does not record who acted: two or more
accounts' videos record at the same time in S3, S5, S6 and S7.

`extra` is how many seconds the picture may run beyond its sentence. Longer source footage is trimmed from the
start of each shot, so the result at its end is always kept. assemble.py scales every `extra` down by one factor
until the film fits its 300 s.
"""
from __future__ import annotations

STORY: dict[str, tuple[str, list[tuple]]] = {
    # 0:00 The producer arrives on GEX and starts its first project: the opening narration sets the scene over it.
    "OPEN": ("S1", [
        (0, [("producer_ceo", ("pause", "login page", 1), ("type", "email", 1))], 3),
        (1, [("producer_ceo", ("type", "password", 1), ("click", "Sign in", 1))], 3),
        (2, [("producer_ceo", ("pause", "top bar", 1), ("pause", "top bar", 1))], 2),
        (3, [("producer_ceo", ("click", "+ New Project", 1), ("type", "Project name", 1))], 3),
    ]),
    "S1": ("S1", [
        (0, [("producer_ceo", ("select", "Molecule", 1), ("type", "Longitude", 1))], 4),
        (1, [("producer_ceo", ("type", "Capacity", 1), ("type", "CapEx", 1))], 2),
        (2, [("producer_ceo", ("select", "Power model", 1), ("pause", "power model", 1)),
             ("producer_ceo", ("click", "Create & open project", 1), ("pause", "Kutch Solar Hydrogen Demo created", 1))], 4),
        (3, [("producer_ceo", ("type", "Subproject id", 1), ("pause", "subproject linked", 1)),
             ("producer_ceo", ("type", "Hydrogen t/yr", 1), ("click", "Record transfer", 1))], 7),
        (4, [("producer_ceo", ("pause", "no transfer price", 1), ("pause", "no transfer price", 1))], 2),
        (None, [("producer_ceo", ("type", "Engineer's user id", 1), ("pause", "technical edit granted", 1))], 3.5),
    ]),
    "S2": ("S2", [
        (0, [("epc_engineer", ("pause", "top bar", 1), ("pause", "top bar", 1))], 1),
        (1, [("epc_engineer", ("upload", "EPC_cost_basis_H2", 1), ("pause", "preview", 1)),
             ("epc_engineer", ("click", "All entries", 1), ("pause", "H2-03", 1))], 6),
        (2, [("epc_engineer", ("upload", "EPC_cost_basis_MeOH", 1), ("pause", "M-03", 1))], 4),
        (3, [("epc_engineer", ("click", "Save Cost Basis", 2), ("pause", "cost basis v1 saved", 2))], 2),
        (4, [("epc_engineer", ("click", "Run TEA", 2), ("pause", "CLM-MBC-", 2))], 3),
        (5, [("epc_engineer", ("click", "Results", 2), ("pause", "Required price", 2))], 3),
        (6, [("epc_engineer", ("click", "Capital tab", 2), ("pause", "M-03", 2))], 3),
    ]),
    "S3": ("S3", [
        (0, [("ie_engineer", ("pause", "top bar", 1), ("pause", "top bar", 1)),
             ("ie_engineer", ("type", "Review conditions", 1), ("pause", "Review conditions:", 1)),
             ("ie_engineer", ("click", "Generation Yield Study: Review", 1), ("pause", "Finding:", 1))], 10),
        (None, [("ie_engineer", ("click", "Generation Yield Study: Review", 2), ("pause", "finding resolved", 1))], 4),
        (1, [("cert_reviewer", ("pause", "top bar", 2), ("pause", "top bar", 2)),
             ("cert_reviewer", ("click", "Temporal", 1), ("pause", "electricity provenance", 1)),
             ("cert_reviewer", ("click", "Certification Scheme Selected", 1), ("pause", "scheme:", 1))], 5),
        (2, [("cert_reviewer", ("click", "GHG Methodology", 1), ("pause", "Finding:", 2))], 6),
        (3, [("cert_reviewer", ("pause", "certification readiness", 1), ("pause", "certification readiness", 1))], 1),
        (4, [], 0),                    # spoken over the readiness screen: what is supported and what is missing
    ]),
    "S4": ("S4", [
        (None, [("bank_analyst", ("pause", "login page", 1), ("click", "Sign in", 1))], 4),
        (0, [("bank_analyst", ("pause", "top bar", 1), ("pause", "top bar", 1)),          # "Sydney" in its top bar
             ("bank_analyst", ("pause", "projects shared", 1), ("pause", "projects shared", 1), 0.0)], 3),
        (1, [("bank_analyst", ("click", "open project Kutch e-Methanol", 1), ("pause", "published case", 1))], 6),
        (2, [("bank_analyst", ("pause", "restricted", 1), ("pause", "restricted", 1))], 1),
        (3, [("bank_analyst", ("pause", "Record your review", 1), ("select", "Decision", 1))], 3),
        (4, [("bank_analyst", ("type", "Conditions", 1), ("pause", "on v1", 1))], 4),
    ]),
    "S5": ("S5", [
        (0, [("buyer_commercial", ("goto", "Market Discovery", 1), ("pause", "FCA seller", 1))], 3),
        (1, [("buyer_commercial", ("click", "Create RFQ", 1), ("type", "Max Price", 1)),
             ("buyer_commercial", ("type", "Named place", 1), ("click", "Publish RFQ", 1))], 6),
        (2, [("buyer_commercial", ("click", "Find supply", 1), ("pause", "need evidence", 1)),
             ("buyer_commercial", ("click", "Show each requirement", 1), ("pause", "Delivery basis", 1))], 5),
        (3, [("buyer_commercial", ("pause", "No EU RFNBO claim", 1), ("pause", "No EU RFNBO claim", 1)),
             ("x1_commercial", ("pause", "top bar", 2), ("pause", "Excluded:", 1))], 5),
        (4, [("buyer_commercial", ("click", "Ask (non-binding)", 1), ("pause", "non-binding enquiry sent", 1))], 6),
    ]),
    "S6": ("S6", [
        (0, [("buyer_commercial", ("pause", "top bar", 1), ("pause", "top bar", 1)),
             ("buyer_commercial", ("click", "Propose (binding)", 1), ("pause", "It binds", 1))], 3),
        (1, [("buyer_commercial", ("click", "Confirm proposal", 1), ("pause", "Proposed", 1))], 2),
        (2, [("producer_commercial", ("pause", "top bar", 2), ("pause", "top bar", 2)),
             ("producer_commercial", ("goto", "Your Matches", 1), ("pause", "Arabian Sea", 2))], 3),
        (3, [("producer_commercial", ("click", "Accept", 1), ("pause", "Agreed", 1))], 3),
        (4, [("producer_ceo", ("pause", "A contract is a draft", 2), ("pause", "four-eyes", 1)),      # each side's
             ("buyer_ceo", ("pause", "A contract is a draft", 4), ("pause", "both parties", 1))], 6),  # approver
        (5, [("producer_ceo", ("goto", "Contracts", 1), ("pause", "the contract on the producer", 1)),
             ("producer_ceo", ("click", "Commitment terms", 1), ("pause", "EU RFNBO target", 1))], 4),
    ]),
    "S7": ("S7", [
        (0, [("producer_ceo", ("pause", "the two projects", 1), ("pause", "the two projects", 1)),
             ("producer_ceo", ("click", "Commitment terms", 1), ("pause", "the hydrogen agreement", 1))], 4),
        (1, [("producer_ceo", ("menu", "Calculation Chain", 1), ("pause", "Base case v2", 1)),
             ("bank_analyst", ("goto", "Returns", 1), ("pause", "superseded", 1))], 5),
        (2, [("producer_ceo", ("menu", "Calculation Chain", 2), ("pause", "Internal transfer eliminated", 1))], 4),
    ]),
}
ORDER = ["OPEN", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]

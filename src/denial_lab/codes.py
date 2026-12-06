"""Illustrative, partial reason-code tables and the default category mapping.

These tables are a small teaching subset, paraphrased. The official Claim Adjustment Reason Code
(CARC) and Remittance Advice Remark Code (RARC) lists are maintained by X12 and the Washington
Publishing Company (WPC); use them for anything real. Extend or remap codes in the policy file.
"""

from __future__ import annotations

CATEGORIES = ("eligibility", "authorization", "coding", "medical_necessity", "timely_filing",
              "duplicate", "cob", "other")
GROUPS = ("CO", "PR", "OA", "PI", "CR")

# CARC -> (short paraphrased description, default category)
CARC: dict[str, tuple[str, str]] = {
    "1": ("Deductible amount", "other"),
    "2": ("Coinsurance amount", "other"),
    "3": ("Copayment amount", "other"),
    "4": ("Procedure code inconsistent with the modifier", "coding"),
    "5": ("Procedure code inconsistent with the place of service", "coding"),
    "11": ("Diagnosis inconsistent with the procedure", "coding"),
    "15": ("Authorization number missing or invalid", "authorization"),
    "16": ("Claim lacks information or has a billing error", "coding"),
    "18": ("Exact duplicate claim or service", "duplicate"),
    "22": ("May be covered by another payer (coordination of benefits)", "cob"),
    "23": ("Impact of prior payer adjudication", "other"),
    "24": ("Charges covered under a capitation agreement", "other"),
    "26": ("Expenses incurred before coverage began", "eligibility"),
    "27": ("Expenses incurred after coverage ended", "eligibility"),
    "29": ("Time limit for filing has expired", "timely_filing"),
    "31": ("Patient cannot be identified as the insured", "eligibility"),
    "32": ("Dependent not eligible", "eligibility"),
    "45": ("Charge exceeds the fee schedule or contract (contractual)", "other"),
    "50": ("Not deemed medically necessary", "medical_necessity"),
    "55": ("Treatment deemed experimental or investigational", "medical_necessity"),
    "96": ("Non-covered charge", "other"),
    "97": ("Benefit included in the payment for another service", "coding"),
    "109": ("Claim not covered by this payer", "eligibility"),
    "119": ("Benefit maximum reached", "other"),
    "129": ("Prior processing information appears incorrect", "other"),
    "151": ("Information does not support the number or frequency of services",
            "medical_necessity"),
    "167": ("Diagnosis is not covered", "medical_necessity"),
    "197": ("Precertification or authorization absent", "authorization"),
    "198": ("Precertification or authorization exceeded", "authorization"),
    "204": ("Service not covered under the current benefit plan", "eligibility"),
    "222": ("Exceeds contracted maximum hours, days or units", "other"),
    "242": ("Service not provided by a network provider", "authorization"),
    "252": ("Attachment or other documentation required", "coding"),
    "253": ("Sequestration reduction", "other"),
}

# Adjustments that are payment mechanics, not denials: patient share, prior payer, contractual
# write-off, sequestration. Anything else outside the PR group counts as a denial or reduction.
NON_DENIAL = frozenset({"1", "2", "3", "23", "45", "253"})

RARC: dict[str, str] = {
    "M15": "Separately billed services were bundled",
    "N4": "Prior insurance carrier explanation of benefits missing",
    "N19": "Procedure code incidental to the primary procedure",
    "N30": "Patient ineligible for this service",
    "N54": "Claim information inconsistent with the authorized services",
    "N115": "Decision based on a coverage determination",
    "N290": "Rendering provider identifier missing or invalid",
    "N362": "Units of service exceed the acceptable maximum",
    "N522": "Duplicate of a claim already processed",
    "MA130": "Claim has incomplete or invalid information and is unprocessable",
}

DEFAULT_PREVENTABLE = {"eligibility": True, "authorization": True, "coding": True,
                       "medical_necessity": False, "timely_filing": True, "duplicate": True,
                       "cob": True, "other": False}

# Chance a denial of each kind is recovered if worked; planning weights, not measured values.
DEFAULT_RECOVERABILITY = {"eligibility": 0.45, "authorization": 0.40, "coding": 0.80,
                          "medical_necessity": 0.50, "timely_filing": 0.10, "duplicate": 0.05,
                          "cob": 0.70, "other": 0.30}

BUCKETS = (("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("91-120", 91, 120),
           ("120+", 121, 10**9))

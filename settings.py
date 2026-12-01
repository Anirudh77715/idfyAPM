"""Assignment taxonomy in the bank's canonical order."""
CLASSES = [
    "Bank Statement", "Legal Contract", "Proof of Identity", "Proof of Address",
    "Loan Application Form", "Salary Slip", "ITR", "Property & Collateral Documents",
    "Credit Card Application", "Credit Card Statement", "Class 10 Marksheet",
    "Class 12 Marksheet", "Company Constitution & Board Resolution",
    "GST Registration / GST Return", "Audited Financial Statements",
]
CRITICAL = [CLASSES[i] for i in (1, 2, 3, 7, 12, 14)]

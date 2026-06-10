# Invoice Verification in SAP (MIRO)

## Overview

Invoice verification is the final step of the procure-to-pay process. It matches
the vendor invoice against the purchase order and the goods receipt (three-way
match) before payment is released.

## How to post a vendor invoice

1. Open transaction **MIRO** (Enter Incoming Invoice).
2. Enter the **invoice date** and the **vendor's invoice number** in the reference field.
3. Enter the **purchase order number** — the system pulls in the ordered quantities
   and values automatically.
4. Compare the invoice amount with the suggested amount:
   - If they match, the traffic light shows **green** and the invoice can be posted.
   - If they differ, check for price or quantity variances before proceeding.
5. Verify the **tax code** (e.g. V1 for domestic input tax 19%).
6. Click **Simulate** to preview the accounting document.
7. Click **Post** (Ctrl+S). The system generates an invoice document number
   in the format 51xxxxxxxx.

## Three-way match tolerances

| Variance type | Tolerance |
|---------------|-----------|
| Price         | 2% or 50 EUR, whichever is lower |
| Quantity      | No tolerance — must match the goods receipt |

Invoices outside tolerance are **blocked for payment** and appear in the
release list (transaction MRBR). The accounts payable supervisor reviews and
releases blocked invoices weekly.

## Common errors

- **"Balance not zero"**: the entered gross amount does not equal items plus tax.
  Re-check the tax code and the invoice amount.
- **Blocked invoice**: price or quantity variance outside tolerance — do not
  force-release; contact the buyer to resolve the variance first.

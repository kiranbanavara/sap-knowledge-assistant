# SAP Goods Receipt — Process Guide

## Overview

A Goods Receipt (GR) confirms that materials ordered via a Purchase Order (PO)
have been physically received at your plant. Posting a GR in SAP triggers:
- Inventory increase in the receiving storage location
- Goods Receipt / Invoice Receipt (GR/IR) account posting
- Notification to Accounts Payable to expect the vendor invoice

Always post the GR on the day the goods physically arrive — backdating causes
period-end reconciliation problems.

## Transaction code: MIGO (or Fiori app "Post Goods Receipt")

## Step-by-step: Full delivery

1. Open MIGO. In the top-left dropdown select **Goods Receipt**, in the
   adjacent dropdown select **Purchase Order**
2. Enter the Purchase Order number in the field and press Enter
3. The system loads all open PO line items. Verify:
   - Material description matches what was physically delivered
   - Quantity matches the delivery note from the vendor
   - Storage location is correct for your plant
4. Check the **Item OK** checkbox on every line you are confirming
5. In the **Where** tab enter the **Delivery Note** number from the vendor's
   paperwork (mandatory for 3-way matching in invoice verification)
6. Click **Post** (or press F11). Note the Material Document number generated
   (format: 5000xxxxxxx)

## Step-by-step: Partial delivery

If only part of the ordered quantity arrived:

1. Follow steps 1–3 above
2. In the **Quantity** column, overwrite the proposed quantity with the
   quantity actually received
3. Leave **Item OK** unchecked on lines not yet delivered — the PO remains
   open for the remainder
4. Post as normal. The PO will show partial receipt status (traffic light: yellow)

## Step-by-step: Delivery without a Purchase Order (free entry)

For deliveries without a prior PO (emergency procurement approved by management):

1. In MIGO select **Goods Receipt → Other**
2. Enter movement type **501** (receipt without PO, into unrestricted stock)
3. Enter material, quantity, plant, and storage location manually
4. Attach the management approval email in the document attachment (mandatory
   for audit)
5. Notify the purchasing team at purchasing@company.com immediately so they
   can create a retroactive PO

## Common errors

**"Purchase Order has no open items"**
The PO is fully delivered or has been closed by purchasing. Check the PO in
ME23N. If goods are still outstanding, contact purchasing to reopen the line.

**"Storage location not allowed for this movement type"**
The destination storage location is restricted. Use the allowed storage location
for your plant (see plant-specific appendix in the intranet).

**"Account determination error"**
The system cannot find the G/L account for this material/movement combination.
Do not post — contact your SAP key user immediately. Posting with incorrect
account assignment creates manual correction effort in Finance.

**"Quantity exceeds PO quantity by more than tolerance"**
Your company allows a maximum over-delivery of 10%. If the vendor has sent
significantly more than ordered, reject the excess goods or contact purchasing
before posting.

## After posting

- File the vendor delivery note — it is a legal document
- The vendor invoice will be matched against this GR in transaction MIRO
- If the invoice arrives before you post the GR, Accounts Payable will be
  blocked — post the GR as soon as goods arrive, without exception

## Contact

Inventory / warehouse queries: warehouse-team@company.com, ext. 4500  
Accounts Payable queries (invoice matching): ap-team@company.com, ext. 4600

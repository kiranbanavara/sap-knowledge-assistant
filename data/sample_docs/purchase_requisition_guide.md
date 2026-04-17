# SAP Purchase Requisition — Process Guide

## Overview

A Purchase Requisition (PR) is an internal document used to request the procurement of
materials or services. It is the starting point of the procure-to-pay process in SAP S/4HANA.

## When to raise a Purchase Requisition

Raise a PR when:
- You need to purchase materials not available in stock
- You require an external service (e.g. maintenance, consulting)
- Your department needs office supplies above €150 in value

For purchases below €150, use the company credit card process instead.

## How to create a Purchase Requisition in SAP

### Transaction code: ME51N

1. Log in to SAP Fiori Launchpad or SAP GUI
2. Navigate to transaction ME51N (Create Purchase Requisition)
3. Enter the following mandatory fields:
   - **Item category**: Standard (blank) for materials, D for services
   - **Material or short text**: Material number or free-text description
   - **Quantity**: Required quantity in the base unit of measure
   - **Delivery date**: Required date — allow at least 5 working days for standard items
   - **Plant**: Your plant code (e.g. 1000 for Hamburg, 1100 for Munich)
   - **Storage location**: Where the material should be delivered
   - **Cost centre**: Your department cost centre (mandatory for account assignment)
4. Click the Account Assignment tab and enter:
   - **Cost centre**: Must be approved for your user
   - **G/L account**: Will default based on material group — verify it is correct
5. Click Save (Ctrl+S). The system generates a PR number (format: 10xxxxxxx)
6. Note the PR number for your records

## Approval workflow

After saving, the PR automatically routes to your line manager for approval based on:
- Spend threshold: PRs above €5,000 require department head approval
- Material group: Certain categories (IT equipment, services) require additional approval
- Budget check: The system validates against the current budget at time of submission

Expected approval time: 1–2 business days for standard items.

## Common errors and how to fix them

**Error: "Cost centre not found or not authorised"**
Your user ID does not have posting permission for the entered cost centre.
Contact your IT administrator or SAP key user to extend your authorisation.

**Error: "Plant/storage location combination does not exist"**
The storage location entered does not exist for the selected plant.
Check the allowed storage locations with your plant controller.

**Error: "No source of supply found"**
No approved vendor exists for this material in your plant.
Contact the purchasing team (purchasing@company.com) to set up a source list.

## Checking the status of your PR

Use transaction ME53N (Display Purchase Requisition) or the Fiori app
"My Purchase Requisitions" to check the current status:
- **In process**: Awaiting approval
- **Approved**: Approved, will be converted to PO by purchasing team
- **Rejected**: See rejection reason in the document header notes

## Contact

For urgent requirements or questions, contact the procurement helpdesk:
- Email: procurement-helpdesk@company.com
- Internal phone: ext. 4400
- Hours: Monday–Friday, 08:00–17:00 CET

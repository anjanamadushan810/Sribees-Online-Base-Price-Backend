# A bill with a discount (owner 2026-11-30)

## Why
Staff write each item at the price printed on the bill. Some bills (Munchee) take a discount off
the total, so what we really paid is lower. Before this, the order's price already had the
discount worked in by hand, staff typed the printed price over it, and base prices came out ~4%
too high. The system cannot tell a discount from a typing mistake on its own, so staff say so.

## Owner's answers (MCQ 2026-11-30)
1. The discount comes off **every item at one rate** (net / gross). Free units stay free.
2. Switch OFF and the invoice total differs from the items: **warn, never block** (staff can
   switch it on, fix the numbers, or save as it is).
3. The invoice total is **goods only** -- transport is its own field and is added afterwards.
4. Both the **staff app** and the **Supply web** Receive page.

## What it does
- Staff app submit sheet + old receive form + web Receive page: a switch "the bill has a
  discount" beside the invoice total. The sheet shows the items total at the entered prices and,
  when on, "Discount Rs X (p%)".
- Server (`receiving.spread_discount`): needs an invoice total below the items total; every line's
  unit price and value come down by the same rate; the few cents of rounding go on the largest
  line so the lines add up to the invoice total exactly (Finance can then match the invoice).
  Base price = the discounted price + its transport share. `receipts.bill_discount` (mig 0032)
  keeps the amount; the receipt.posted event and the audit row carry it.

## Done when (pass/fail)
- [x] 5% off 44,000 -> lines 190 / 380, total 41,800 + transport, bill_discount 2,200 (test)
- [x] odd numbers: lines add up to the invoice total to the cent (test)
- [x] switch off: prices stay as entered (test); staff-app draft finish path (test)
- [x] no total / total not lower with the switch on -> refused with a clear message (test)
- [ ] dev: a staff phone (0.7.0+12) receives a discounted test order; base prices are net
- [ ] owner says deploy to prod (migration 0032 + web + APK)

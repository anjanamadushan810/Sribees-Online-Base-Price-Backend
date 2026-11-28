# Damaged goods at receiving — plan

Owner request 2026-11-29. Decisions came from the owner's multiple-choice answers.

## What the owner wants

Sometimes a delivery item arrives damaged. Staff must not put a QR label on it or add it to
sellable stock. Instead they set the damaged quantity aside, the same way they set aside
"held without QR" units today. The owner or a manager decides later what happens to it.

| Question | Owner's answer |
|---|---|
| Who decides between return and loss, and when? | Owner or manager decides later, on the web |
| What happens with money on a return? | The supplier sends new goods; the bill is not reduced |
| Is a photo needed? | Yes, required |
| Does damage found later in the store use this too? | Not now. Use the existing web write-off |

## How it works

1. **Staff app, receiving.** Each product line gets a "Damaged" quantity next to the QR units
   and held units. Saving a damaged quantity needs at least one photo. Damaged units take no
   QR labels.
2. **On finish.** Damaged units become a batch with status `damaged`. That batch:
   - is never sent to SRIBEES Online;
   - cannot be picked, scanned or transferred;
   - stays in Finance at its cost, because the bill is paid in full.
3. **Web: "Damaged goods" list** (owner and purchasing or manager roles). Each entry shows the
   product, quantity, supplier, order, photos and date. There are two actions:
   - **Return for replacement.** The batch becomes `return_pending`. The order keeps that
     quantity open as "replacement due", at no new cost. When the supplier's new units
     arrive, staff receive them on the same order with QR labels, at the original unit cost
     and with no bill price. The damaged batch then goes to `returned`, and stock leaves
     with no loss entry.
   - **Loss.** This uses the existing write-off with reason `damaged` and the existing
     approval rule. Once approved, Finance posts the loss journal as it does today.
4. **Audit.** Every step writes to `audit_log`, with who did it and when.

## Done (pass/fail)

- [ ] On dev, staff save a line with 20 QR units and 4 damaged units with a photo. Finishing
      gives 20 available units and 4 damaged units. Online receives exactly 20.
- [ ] Saving damaged units without a photo is refused with a clear message.
- [ ] Damaged units take no QR labels, and scanning a label never lands on a damaged batch.
- [ ] A damaged batch cannot be picked, transferred or sent to Online. Tests cover this.
- [ ] Web "Damaged goods" shows the entry with its photos.
- [ ] Return for replacement: the order shows the open "replacement due" quantity. Receiving
      the replacement adds the units at the original cost with no extra Finance payable. The
      damaged batch closes as `returned`.
- [ ] Loss: the request goes through the write-off approval, and the journal posts once
      approved.
- [ ] The full Supply test suite passes, and migrations replay twice on a throwaway Postgres.
- [ ] Staff app: an APK is built and its version matches pubspec and the profile screen.
- [ ] **Before the prod deploy, the owner is told so staff stop work. The deploy happens only
      after the owner confirms.**

## Order of work

Backend (migration, services, tests) → dev deploy → web list → staff app → dev end-to-end
test → **ask the owner** → prod deploy (Supply backend + web) → staff APK.

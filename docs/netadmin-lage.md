# Netadmin-läget — mätningar i utvecklingsmiljön

Mätt 2026-12-23 på utvecklingsmaskinen mot test-DB:n `account18`
(psql som postgres: `select name,state from ir_module_module ...`).

## 0.1 Modulstatus i test-DB:n

| Modul | State | Källa |
|---|---|---|
| `contract` | **installed** | /usr/share/odooext-OCA-contract/contract |
| `contract_invoicingplan` | **installed** | /usr/share/odoo-contract/contract_invoicingplan |
| `contract_line_successor` | **installed** | /usr/share/odooext-OCA-contract/contract_line_successor |
| `contract_termination` | **installed** | /usr/share/odooext-OCA-contract/contract_termination |
| `product_contract` | **installed** | /usr/share/odooext-OCA-contract/product_contract |
| `contract_variable_quantity` | **installed** | /usr/share/odooext-OCA-contract/contract_variable_quantity |
| `contract_variable_qty_prorated` | **uninstalled** | /usr/share/odooext-OCA-contract/contract_variable_qty_prorated |
| `contract_variable_qty_hour_bank` | installed | /usr/share/odoo-contract/contract_variable_qty_hour_bank |
| `cron_tick` | installed | /usr/share/odoo-base/cron_tick |

**Konsekvens:** alla beroenden utom `contract_variable_qty_prorated` är
redan installerade. Prorateringsmodulen finns källkodsvis på addons_path men är
inte installerad — `contract_netadmin` får inte ha den som hårt beroende.
Prorateringen kopplas in som en **mjuk** krok: finns modellen/metoden

- `line.compute_prorated(...)` används när den finns, annars inte.

Utdata (state): `contract installed, contract_invoicingplan installed,
contract_line_successor installed, contract_termination installed,
contract_variable_qty_hour_bank installed, contract_variable_qty_prorated
uninstalled, contract_variable_quantity installed, cron_tick installed,
product_contract installed`.

## 0.2 contract_line_successor — anropskrav

Källa: `/usr/share/odooext-OCA-contract/contract_line_successor/models/contract_line.py`

| Metod | Rad | Krav |
|---|---|---|
| `_compute_allowed` | 98 | Räknar fram `is_plan_successor_allowed`, `is_stop_plan_successor_allowed`, `is_stop_allowed`, `is_cancel_allowed`, `is_un_cancel_allowed` ur `get_allowed(...)` (`contract_line_constraints.py`). Kräver `date_start` satt. |
| `_compute_state` | 188 | `state` är **beräknad ur dagens datum** (inte lagrad): `upcoming` (date_start > idag), `in-progress` (start ≤ idag ≤ slut eller slut saknas), `upcoming-close` (termination_notice_date passerat och ej auto-renew/manual), `to-renew` (slut passerat + manual_renew_needed/is_auto_renew utan successor), `closed` (slut passerat), `canceled` (is_canceled). |
| `stop(date_end, manual_renew_needed=False, post_message=True)` | 410 | Kräver `is_stop_allowed` på **alla** rader i recordsetet (rad 418 kastar ValidationError "Stop not allowed for this line"). Om `date_end < date_start` → `cancel()` i stället. Sätter `date_end` (bara tidigareläggning — sänker aldrig befintligt slutdatum) + `is_auto_renew=False`, `manual_renew_needed`. |
| `plan_successor(date_start, date_end, is_auto_renew, recurring_next_date=False, post_message=True)` | 475 | Kräver `is_plan_successor_allowed` (rad 495). Kopierar raden (`_prepare_value_for_plan_successor`, rad 451), sätter `predecessor_contract_line_id = self.id`, skapar ny rad och sätter `successor_contract_line_id`. Kräver att föräldern har `date_end` (constraint rad 149-155: en rad med successor **måste** ha date_end). |
| `_check_overlap_successor` | 159 | Constraint: `date_end >= successor.date_start` → ValidationError. Bytdatumet måste ligga **efter** den gamla radens slutdatum. |
| `_check_overlap_predecessor` | 168 | Constraint: `date_start <= predecessor.date_end` → ValidationError. |

**Anropskrav för CHANGE (sammanfattning):**

1. Gammal rad måste ha `is_plan_successor_allowed` och `is_stop_allowed`.
2. `stop(bytdatum)` sätter `date_end = bytdatum`; därefter får den nya radens
   `date_start` vara **> date_end** (annars overlap-krasch).
3. `plan_successor(...)` kopierar gammal rad — **tjänstekoden kopieras i
   efterhand**, så den nya radens `product_id`/`netadmin_service` skrivs om
   **efter** skapandet (eller via `write()` på successor).
4. `is_auto_renew` ska sättas `False` på gammal rad (görs av `stop()`).

**Fällan:** `stop()` sänker aldrig ett befintligt `date_end` (om `rec.date_end`
finns och är ≤ `date_end` skrivs bara auto-renew-fälten — rad 434-440). En rad
med långt `date_end` kan alltså inte förlängas med `stop()`; uppsägning som ska
**tidigarelägga** slutdatum fungerar, förlängning görs med successor eller
ändrad `date_end` direkt.

## 0.3 contract_variable_qty_prorated + contract_invoicingplan

Källa: `contract_variable_qty_prorated/models/contract_line.py` (rad 10-60),
`/usr/share/odoo-contract/contract_invoicingplan/models/contract_invoice_sub.py`
(rad 93-174).

- `compute_prorated(period_first_date, period_last_date, invoice_date)` (rad 10)
  → returnerar en **multiplikator** (andel av perioden) ur
  `_invoiced_days(real) / _invoiced_days(theoretical)`.
- Den är avsedd att anropas ur `_get_quantity_to_invoice` (per period) —
  **inte** ur stubben.
- `contract_invoicingplan._cron_action_create_move` (rad 145) körs dagligen
  (`data/ir_cron.xml`, 01:00) och för varje `contract.invoice.stub` med
  `date = idag` och `account_move_id = False`:
  1. skriver `active_stub_start_date`/`active_stub_end_date` på kontraktet
  2. `_set_contract_line_next_period_date(stub)` (sätter `recurring_next_date`
     och `next_period_date_start/end`)
  3. `_recurring_create_invoice(stub.date)`

**Proreringspunkten är alltså steg 3 → `contract.line._get_quantity_to_invoice`
(period_first_date, period_last_date, invoice_date).** Där kan per-raden
delfaktureras med periodens datum — inte i stubben, eftersom stubbens belopp
räknas av `_compute_contract_lines` och skrivs över där.

⚠ `_compute_contract_lines` (contract.py rad 130-137) summerar
`qty × price_unit` **utan rabatt** och `_compute_amount_forecast` söker globalt
(rad 33-38) — kända defekter, rättas inte i denna ändring (uppgift 5.3).

## 5.3 Känd defekt i contract.invoice.stub (rättas EJ här)

Två fel i `/usr/share/odoo-contract/contract_invoicingplan`:

1. `contract.py` `_compute_contract_lines` (rad ~130-137) summerar
   `qty × price_unit` **utan rabatt** — stubbens belopp blir för högt när
   raden har `discount`.
2. `contract_invoice_sub.py` `_compute_amount_forecast` (rad ~33-38) söker
   globalt utan `("contract_id", "=", rec.contract_id.id)`-filter, så prognosen
   kan läsa ett annat kontrakts faktura.

**Följd:** stubbeloppet är inte samma sak som fakturaradens belopp vid rabatt.
Faktureringen sker ändå via `_recurring_create_invoice` (som räknar rätt),
men planeringsbeloppet stämmer inte.

**Uppföljning:** egen OpenSpec-ändring i `odoo-contract` (rätta summan och
filtret + test). Inte i `netadmin-onapi-anslutning` — annat ansvar.

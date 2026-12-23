# odoo-contract (Vertel)

Vertel-tillägg till OCA `contract` (avtalshantering). Gren `18.0`.
OCA-basen ligger i `github.com/vertelab/odoo-oca-contract` (→ `/usr/share/odooext-OCA-contract`).

## Moduler

| Modul | Vad den gör |
|---|---|
| `contract_invoicingplan` | **Faktureringsplan** — `contract.invoice.stub` + cron som skapar `account.move` |
| `contract_variable_qty_hour_bank` | Timbank (timmar köpta i förskott, förbrukas via tidrapportering) |
| `contract_monthly_value` | `monthly_value` på kontrakt |
| `contract_edit_active_lines` | Tillåter att tilldela aktiva rader |
| `contract_recurring_event` | Återkommande kalenderhändelse per kontrakt |
| `contract_loan` | Lån (avtalsknutet `account_loan`) |
| `contract_aaw` | Ändrings-/tilläggsarbete (ÄTA, via projekt och tidrapportering) |
| `account_agreement` / `agreement_*` | Avtalskoppling enligt OCA-agreement |
| `cpi_table`, `pricelist_cpi` | Konsumentprisindex (indexering av prislista) |
| `sale_contract` | Säljorder → kontrakt |
| `contract_netadmin` | **Netadmin-koppling**: anläggning (`accessId`), tjänstekod på raden, orderkö (`netadmin.order`) + händelselogg |
| `contract_netadmin_onapi` | ON-API-klienten (Netadmin Nine): endpoint-upptäckt, skicka order, polla `orderevents`, webbhook-ingång |
| `contract_netadmin_portal` | **Mina sidor**: kunden kan avropa/uppgradera/nedgradera/säga upp — skapar en order, ändrar aldrig kontraktet |
| `product_contract_deprecated` | Gammal modul — ska inte användas (OCA `product_contract` gäller) |

## Netadmin-flödet (netadmin-onapi-anslutning)

```
Mina sidor (wizard) → netadmin.order (state=ready)
        ↓ cron.task: netadmin_send_orders
   ON-API POST /onapi/<ver>/orders/  → state=received
        ↓ cron.task: netadmin_poll_order_events (eller webbhook)
   DONE_SUCCESS → netadmin.order._apply()  → kontraktet ändras EN gång
        ↓
   contract_invoicingplan: contract.invoice.stub → account.move (batch)
```

- Inställningar: `ir.config_parameter` under `contract_netadmin_onapi.*`
  (`enabled`, `base_url`, `version`, `credential_ref`, `webhook_token_ref`,
  `timeout`, `max_retries`). **Nyckeln själv ligger i keykeep** —
  parametern bär bara namnet på keykeep-posten.
- På kontraktet: `netadmin_access_id` (anläggningen). På raden:
  `netadmin_service`, `netadmin_subscription_id`, `netadmin_sp_reference`,
  `netadmin_characteristics`, `netadmin_equipment`, `netadmin_is_suspended`.
- Kontraktsändringen sker bara i `netadmin.order._apply()` och bara på
  kvittens (`DONE_SUCCESS`). Där används OCA:s `stop()`/`plan_successor()` —
  aldrig direkt skrivning av `date_end`.

### Kända beroenden

- `contract_line_successor`, `contract_termination`, `product_contract`,
  `contract_variable_quantity` måste vara installerade.
- `contract_variable_qty_prorated` är **valfri**: `_netadmin_proration_ratio`
  använder `compute_prorated` när den finns, annars en egen kvot.
- ON-API definierar **ingen webhook för orderstatus** — pollning av
  `orderevents?since=` är den garanterade vägen. Webbhook-routern
  (`/netadmin/onapi/event`) är snabbväg där operatören erbjuder en sådan.

### Kända defekter (ej rättade här)

- `contract_invoicingplan`: `_compute_contract_lines` saknar rabatt i summan;
  `_compute_amount_forecast` söker globalt utan `contract_id`-filter.
  Se `docs/netadmin-lage.md` §5.3.

## Dokumentation

- `docs/netadmin-lage.md` — modulstatus i test-DB:n, anropskrav för
  `contract_line_successor`, prorateringspunkten, kända defekter.
- `docs/onapi-2.6-kontrakt.md` — ON-API 2.6-kontraktet som klienten bygger på.

## Utveckling

```bash
checkmodule -d <test-db> -m contract_netadmin -t -l test
checkmodule -d <test-db> -m contract_netadmin_onapi -t -l test
checkmodule -d <test-db> -m contract_netadmin_portal -t -l test
```

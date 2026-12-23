# ON-API 2.6 — kontraktet modulen bygger på

Källa: `github.com/on-api/on-api`, gren `master`, katalog `2.6.0/`
(publika specen, läst 2026-12-23). Alla sökvägar nedan är relativa till den.

⚠ **Netadmins implementation är licensierade add-ons per version**
(2.2, 2.3, 2.4 enligt Netadmins produktsida). Klienten läser därför
`GET /onapi/<version>/` och respekterar listan — se §Upptäckt.

## Upptäckt — `common/endpoints.md`

`GET /onapi/2.6/` → lista med objekt per endpoint:

```json
{ "name": "order", "endpoint": "/onapi/2.6/order/", "version": "2.6",
  "documentation": "https://...", "note": "...",
  "unsupportedFields": ["requestedDateTime"] }
```

- `endpoint` (obligatoriskt), `version`, `documentation`.
- `unsupportedFields` (valfri): fält som implementationen **inte** stöder.
- Upptäckten är obligatorisk och endpoint-sökvägen kan skilja sig från
  dokumentationens (t.ex. annan host).

## Orders — `spec/orders.md`

`POST /onapi/2.6/orders/` → `201 CREATED` + `Location`. Svarsobjekt:
`orderId`, `path`, `accessId`, `service`, `operation`, `state`,
`subscriptionId`, `spReference`, `spSubscriptionId`, `requestedDateTime`,
`expectedCompletionDate`, `characteristics`, `equipment`, `forcedTakeover`,
`message`.

### Operationer och obligatoriska fält (spec/orders.md §operation)

| Operation | Obligatoriska fält i request | Beteende |
|---|---|---|
| `ACTIVATE` | `accessId`, `service` | skapar nytt abonnemang |
| `DEACTIVATE` | `subscriptionId` | tar bort abonnemanget |
| `SUSPEND` | `subscriptionId` | tillståndsändrar abonnemang → SUSPENDED (fakturering fortsätter) |
| `RESUME` | `subscriptionId` | SUSPENDED → ACTIVE |
| `MODIFY` | `subscriptionId` | uppdaterar parametrar |
| `CHANGE` | `subscriptionId`, `service` | byter tjänst på samma abonnemang |

Övriga fält: `spReference` (obligatoriskt), `spSubscriptionId` (valfritt),
`requestedDateTime` (valfritt; förbi datum → körs direkt), `externalNote`,
`characteristics` (fixedIp, ipAddress[], SLA), `equipment`
(vendorId, macAddress), `forcedTakeover` (kräver att accessen anger
`forcedTakeoverPossible`).

### Tillstånd (spec/orders.md §States)

`RECEIVED` → `IN_PROGRESS` → `DONE_SUCCESS` / `DONE_FAILED`.
Enklaste implementation hoppar direkt till `DONE_SUCCESS`/`DONE_FAILED`.
**Så fort ordern lämnat `RECEIVED` får den inte ändras** (`PUT`/`PATCH`/`DELETE`
gäller bara i `RECEIVED`).

### Lästa endpoints (spec/orders.md)

- `GET /onapi/2.6/orders/` — alla öppna
- `GET /onapi/2.6/orders/?accessId={accessId}`
- `GET /onapi/2.6/orders/?state="RECEIVED"`
- `GET /onapi/2.6/orders/{orderId}`

## Orderhändelser — `spec/orderevents.md`

`GET /onapi/2.6/orderevents/` → lista; `?since={event}` ger nya sedan förra
hämtningen. Listan är **oföränderlig** (event registreras vid tillståndsbyte).

```json
{ "event": "<id>", "order": { "path": "...", "accessId": "...",
  "service": "...", "operation": "ACTIVATE", "state": "DONE_SUCCESS",
  "message": "" } }
```

`event` är nyckeln för nästa `since`.

## Allmänna händelser — `spec/events.md`

`GET /onapi/2.6/events/` → `type` (CREATE/UPDATE/DELETE), `objectType`
(accesses/orders/subscriptions/tickets), `objectId`, `path`, `time`.
Använder `Last-Modified`-headern; nästa hämtning skickar
`If-Modified-Since`; `304 Not Modified` när inget nytt. Händelser sparas
minst 24 h. **Ska vara lättviktig** — avsedd för tät pollning.

## Övriga endpoints

- `spec/accesses.md` — `/accesses/`, `/accesses/{accessId}` (adress,
  tjänster, abonnemang; i 2.6 flyttade tjänster/abonnemang ut till egna
  endpoints; nya `nationalAddressUUID`, `priceGroup`)
- `spec/services.md` — `GET /services/{accessId}` (tillgängliga tjänster,
  `forcedTakeoverPossible`, `connectionDateTime`)
- `spec/subscriptions.md` — `GET /subscriptions/{accessId}` (aktiva
  abonnemang med `subscriptionId`, `operationalState`, `option82`)
- `spec/tickets.md`, `spec/option82_lookup.md`, `spec/dhcplookup.md`,
  `spec/technical_info.md`, `spec/invoice_specification.md`
- SP-sidan (`spec_sp/`): `order`, `coorder`, `ordernotice`, `products`,
  `contacts`, `web_portal`

## Händelsekällor — webhook finns INTE för orderstatus

Genomsökning av hela `2.6.0/` (spec + spec_sp + common) efter
`webhook`/`callback`:

- **Ingen webhook, inget push-API och ingen callback-URL för orderstatus.**
- `spec_sp/ordernotice.md` (`POST /onapi/2.6/activationnotice/`) är
  **CO → SP** när CO:n själv aktiverat något ("historisk integrationsväg,
  ofta via e-post") — inte en orderstatusnotifiering.
- Enda förekomsten av "callback" i hela repot är `archive/ordernotificationapi.md`
  rad 76–89 (arkiverad, icke-gällande).

**Slutsats:** pollning av `orderevents` (med `?since=`) är den enda
garanterade vägen för orderstatus i ON-API 2.6, och `events` med
`If-Modified-Since` den lätta komplementvägen. En webbhook-route byggs för
nätoperatörer som erbjuder den utanför specen, men kan aldrig vara enda vägen.

## Skillnader 2.4 → 2.6 (för konfigurerbar version)

`2.6.0/changelog.md`:
- Ny `services`-endpoint; `accesses` delades upp (tjänster → `services`,
  abonnemang → `subscriptions`)
- Borttagna fält i `accesses`: `coNetworkAgreement`, `coFiberConverter`,
  `coCpeSwitch`, `coCpeRouter`
- `subscriptions`: **get one** tillagt
- `technical_info`: parametrar tillagda/ommöblerade
- `invoice_specification`: fältnamn ändrade (`spName`, `access`, ...)

⚠ Klienten får därför **inte** hårdkoda fältnamn ur `accesses` utan att
kontrollera versionen — och ska läsa endpoints ur upptäckten.

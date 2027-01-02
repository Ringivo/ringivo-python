# ringivo

The Python client for the Ringivo API: send a fax, read one, list them,
cancel one, fetch its pages, read your customers, manage their fax accounts,
register the webhooks that tell you what happened, and verify what arrives.
It also reads your customers' phone systems — the subscribers, their
registrations and the call log — places a call from one, and sets the web
page their phone apps show in the menu. For text
messaging it records a text your own system already sent, reads the texts
sent to your numbers, and parses the `message.*` webhook events. It sets the
name that people see when one of your numbers calls them.

```
pip install ringivo
```

Upgrade notes and breaking changes: [CHANGELOG.md](https://github.com/Ringivo/ringivo-python/blob/main/CHANGELOG.md).

Python 3.10 or newer. Two runtime dependencies: `httpx`, and
`typing-extensions` (4.10 or newer) on every supported interpreter — the
generated types use `TypedDict(closed=True)`, which no version of the
standard library's `typing` carries.

**There are two clients: `Ringivo` and `AsyncRingivo`.** They take the same
arguments and have the same methods; the async one awaits them. Pick the one
that matches your program and do not mix them: each client's authentication
refuses the other's transport rather than quietly sending your requests
without a token, so an `httpx.AsyncClient` handed `Ringivo`'s auth — or an
`httpx.Client` handed `AsyncRingivo`'s — raises `NotImplementedError` naming
the reason.

## Your base URL and your credential

There is no default host, and none is compiled in. Your provider gives you
the API root, a client id, a client secret, and the id of the tenant your
credential acts for; everything in this README uses
`https://api.yourprovider.example` where yours goes.

```python
with Ringivo(
    base_url="https://api.yourprovider.example",
    client_id="0198c4a1-1f2e-7a3b-9c40-5f6e7d8a9b01",
    client_secret="9tK2xr4mQ7vBnZ1sD5hL0pWfC8jY3aE6",
    tenant="0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8",
    scopes=["fax:read", "fax:write"],
) as client:
    ...
```

On the first call the client sends all of that in one request and gets back
a bearer token that lasts about a quarter of an hour. It caches the token,
mints a new one a minute before that one expires, and mints another if the
platform ever refuses one — you never handle the token.

**Ask for the scopes you need.** The client refuses to construct without
`scopes=`, and raises `ValueError` naming the fix: a request that asks for
no scopes authorises nothing, so the platform refuses it — a 400 you would
otherwise meet on your first call rather than on the line that caused it.
Ask for more than your credential was granted and the extra is dropped
rather than refused, as long as one scope survives, so a call can still fail
later at the resource. The scopes this client's calls need are `fax:read`
and `fax:write` for faxes, and `fax-accounts:write` for opening, changing or
deleting a fax account — a reseller-tier scope, so a credential issued for
one customer cannot hold it however it is asked for. The webhook calls need
`webhooks:read` and `webhooks:write`, except on an endpoint scoped to one fax
account: a `fax:*` token already reaches those. The phone-system calls need
`pbx-users:read` for subscribers and their devices, `pbx-call-records:read`
for the call log, and `pbx-calls:write` to place a call. Recording a text
you already sent needs `messages:record`, and the outbound caller name of a
number needs `numbers:update`.

A client that provisions accounts and then reads them asks for both:

```python
with Ringivo(
    base_url="https://api.yourprovider.example",
    client_id="0198c4a1-1f2e-7a3b-9c40-5f6e7d8a9b01",
    client_secret="9tK2xr4mQ7vBnZ1sD5hL0pWfC8jY3aE6",
    tenant="0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8",
    scopes=["fax:read", "fax-accounts:write"],
) as provisioning:
    account = provisioning.fax_accounts.create(
        customer="0198c4a1-4d5e-7f60-a172-3c4d5e6f7081",
        name="Front desk",
    )
    print(account.id, account.retention_days)
```

**`tenant=` is required**, and it is a required argument rather than a
checked one: leave it out and Python refuses the constructor by name. There
is no inference behind it — a mint that names no tenant is refused.

Pass `customer=` as well when your credential was issued for one customer
inside that tenant. Both selectors NAME a grant your provider already wrote
for your credential; they never widen one, and a selector no grant covers is
refused with a 400 however good your credentials are.

## Send a fax

```python
from pathlib import Path

from ringivo import Ringivo

with Ringivo(
    base_url="https://api.yourprovider.example",
    client_id="0198c4a1-1f2e-7a3b-9c40-5f6e7d8a9b01",
    client_secret="9tK2xr4mQ7vBnZ1sD5hL0pWfC8jY3aE6",
    tenant="0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8",
    scopes=["fax:read", "fax:write"],
) as client:
    fax = client.faxes.send(
        fax_account="0198c4a1-3c4d-7e5f-9061-2b3c4d5e6f70",
        to="+13025556789",
        file=Path("chart-4471.pdf"),
        client_reference="chart-4471",
    )

    print(fax.id, fax.status)  # 0198c4a1-… queued
```

`send()` returns as soon as the fax is **accepted**. The render and the call
happen afterwards, so `status` is `queued` here — read the fax again to see
how it ended:

```python
    finished = client.faxes.get(fax.id)
    print(finished.status, finished.pages_transferred)
```

Point at pages instead of uploading them with `urls=[...]` (up to five
`https` links). Uploads and URLs cannot be mixed in one request.

### Retrying a send safely

Every send carries an `Idempotency-Key`, and the client invents one when you
do not pass it. If you intend to **retry** a send whose response you never
saw — a timeout, a dropped connection — pass your own key and reuse it. The
server replays the first fax instead of sending a second, and tells you it
did. The same key with a different request (other pages, another number) is
refused with a 422 `idempotency_key_reused`, and nothing is sent. The same
key while the first send still runs is refused with a 409
`idempotency_key_in_use`; send it again after `error.retry_after` seconds,
with the same key. A key is 1 to 255 printable ASCII characters. An empty
key is sent as given and refused with a 400 `idempotency_key_required`; only
`None` gets a fresh key:

```python
    fax = client.faxes.send(
        fax_account=account_id,
        to="+13025556789",
        file=pdf_bytes,
        idempotency_key="chart-4471-attempt-1",
    )

    if fax.idempotent_replay:
        print("this was already sent")
```

## Read, list, cancel, download

```python
fax = client.faxes.get(fax_id)

page = client.faxes.list(direction="inbound", read=False, tags={"clinic": "north"})
for fax in page:
    print(fax.id, fax.from_, fax.pages_total)

if page.next_cursor:  # newest first; follow the cursor
    page = client.faxes.list(after=page.next_cursor)

client.faxes.cancel(fax_id)  # before the far end answers

pdf = client.faxes.media(fax_id)  # the document's bytes
Path("received.pdf").write_bytes(pdf)
```

`media()` mints a short-lived download link and follows it for you. Use
`media_link()` instead if you want the URL and its expiry — but do not cache
it or pass it on: anyone holding it reads that document.

`thumbnail_link()` mints the same kind of link for the first-page preview, a
PNG — the one a list screen shows beside each fax.

### Walking the whole collection

A page holds 25 rows by default, up to a ceiling of 100 with `page_size=`.
To backfill every fax matching a filter, follow `next_cursor` — the
server's own cursor — until it comes back `None`:

```python
faxes = []
after = None
while True:
    page = client.faxes.list(direction="inbound", after=after)
    faxes.extend(page)
    if page.next_cursor is None:  # the last page
        break
    after = page.next_cursor
```

`after=` walks forward; `before=` walks backward from a cursor instead —
how you poll for rows that arrived since your last read.

## Fax accounts

A fax account is a customer's container: the numbers routed to it, the faxes
sent and received on it, and the settings that govern both. Opening,
changing and deleting one is `client.fax_accounts`.

```python
account = client.fax_accounts.create(
    customer="0198c4a1-4d5e-7f60-a172-3c4d5e6f7081",
    name="Front desk",
    header_text="ACME VETERINARY",
    retention_days=365,
)

page = client.fax_accounts.list(customer="0198c4a1-4d5e-7f60-a172-3c4d5e6f7081")
for account in page:
    print(account.id, account.name, account.status)

for number in client.fax_accounts.numbers(account.id):
    print(number.e164, number.status)

client.fax_accounts.update(account.id, status="suspended")  # receive only
client.fax_accounts.delete(account.id)
```

**An account belongs to one customer for its whole life.** Every fax it
holds carries the customer it was sent or received for, so there is no way
to move it and no argument that would try.

**Numbers are attached through the routing API, not here.** A number points
at one destination, and that rule belongs to the number:
`POST /v1/phone-numbers/{id}/routing` with `targetType: fax` and the
account's id in `faxAccount`, through `client.request()`. `numbers()` reads
back what is pointed at this account — all of them, walking the pages for
you, because a half-list of a fax account's numbers looks exactly like a
full one.

```python
    client.request(
        "POST",
        f"/v1/phone-numbers/{number_id}/routing",
        json={"targetType": "fax", "faxAccount": account.id},
    )
```

Send these camelCase names. The API refuses the old `target_type`/`fax_account`
body with a 422 rather than routing the number to the PBX.

### Retention: two rules, either of them off

Retention here DELETES; it never holds anything back.

| Setting | What it does | Off |
|---|---|---|
| `retention_days` | Delete a fax's pages once they are older than this many days. | `None` — kept for ever |
| `retention_pages` | Keep only this many of the newest pages on the account. | `None` — no page limit |

A new account gets your provider's defaults — a year, and no page limit, at
the time of writing — because this client sends nothing for an argument you
did not name.

```python
client.fax_accounts.update(account.id, retention_days=90, retention_pages=5000)
client.fax_accounts.update(account.id, retention_days=None)  # keep for ever
```

Deleting a FAX is never blocked by retention: `DELETE /v1/faxes/{id}`
removes its pages now.

### Changing one setting changes one setting

`update()` is a sparse PATCH: it sends only the arguments you pass, so
suspending an account leaves its retention rules exactly as they were.
`None` is a value rather than an omission — it clears a nullable field.

```python
client.fax_accounts.update(account.id, default_from_e164=None)  # clears it
client.fax_accounts.update(account.id)  # ValueError
```

### Deleting an account

`delete()` DESTROYS the stored pages of every fax on the account and cannot
be undone — download anything worth keeping first. The account then leaves
your listings and the people granted it lose access; the fax records
themselves survive as the billing and audit evidence, and nothing bills
after the delete.

It is refused while any number still routes to the account:

```python
    try:
        client.fax_accounts.delete(account.id)
    except ApiError as refusal:
        if refusal.code == "fax_account_has_routed_numbers":
            print("move or release its numbers first")
```

Branch on `code`, not on the 409: a fax that cannot be cancelled is a 409
too, and it carries no code at all.

### Who may read an account's faxes

Holding the account write permission lets somebody manage an account
without being granted it. A GRANT is how you hand ONE account's faxes and
pages to somebody who holds no such permission — a customer-facing staffer
who should see this customer's faxes and no others. That is
`client.fax_account_users`.

```python
grant = client.fax_account_users.create(
    fax_account=account.id,
    user="0198c4a1-7081-72a3-d4a5-6f7081920314",
)

for row in client.fax_account_users.list(fax_account=account.id):
    print(row.user_email, row.user_id)

client.fax_account_users.delete(grant.id)  # withdraw it
```

A grant is a pair and a fact — this user, this account — and it holds no
settings, so there is no `update()`: you withdraw one by deleting it and
re-make it by creating another. Withdrawing takes nothing else with it, and
somebody who reaches the account by permission rather than by a grant still
reaches it.

Listing and reading grants needs `fax:read`; making and withdrawing them
needs `fax-accounts:write`. The account you grant may be one you hold no
grant on yourself — administering an account is permission-gated while
reading its content is grant-gated, so somebody has to be able to add the
first member.

## Webhook endpoints

An endpoint is where the platform calls you, and what it calls you about.
Registering one is `client.webhook_endpoints`; checking what arrives is
`webhooks.verify()`, further down this page.

```python
    endpoint = client.webhook_endpoints.create(
        url="https://hooks.acme-vet.example/faxes",
        scope_type="fax_account",
        scope_id=account.id,
        events=["fax.received", "fax.delivered"],
    )

    # whsec_… — the only time this is readable. Put it where your
    # receiver can find it; no call reads it back.
    secret = endpoint.secret
```

**The signing secret is in that answer and nowhere else, ever.** Store it
before you do anything else. Every later read of the endpoint publishes
`secret=None`, and that is the platform saying it keeps no readable copy, not
this client failing to find one. Lose it and your only way back is
`rotate_secret()`.

`scope_type` is `tenant`, `customer` or `fax_account`, and `scope_id` names
the one you mean. The three are a containment order, so a reseller-wide
endpoint and a per-account one both hear about the same fax. Neither
`scope_type` nor `scope_id` can be changed afterwards: the delivery record is
the evidence of what that scope was told, so a different scope is a new
endpoint.

`events` is the list you want — **required, and it must name at least one.**
There is no spelling left that means "every event in scope": `None` and `[]`
are each refused before the request is built, exactly as the platform
refuses them. An event name the platform does not publish is a 422 — a typo
would otherwise subscribe you to silence.

Registering needs `webhooks:write`, or `fax:write` for a `fax_account`-scoped
endpoint only. Naming a customer or tenant scope with a `fax:*` token is a
422. Reading needs `webhooks:read`, and a `fax:read` token lists
fax-account-scoped endpoints alone — the wider ones are absent from its page
rather than refused, so an empty result under a `fax:*` token says nothing
about whether a wider endpoint exists.

### Adding an event to an endpoint you already have

`update()` is a sparse PATCH, like `fax_accounts.update()`: it sends only the
arguments you pass. So the fix for "we registered for `fax.received` and the
outbound events never arrived" is one call, and it leaves the URL and the
switch exactly as they were:

```python
    client.webhook_endpoints.update(
        endpoint.id,
        events=["fax.received", "fax.sending", "fax.delivered", "fax.failed"],
    )
```

The list is REPLACED, not merged — send every event you want, not just the
new ones, and it must still name at least one: `[]` is refused. `None` is not
sent as `null` here — passing it alone is the same as naming nothing.

Switching an endpoint off keeps it and its events, and stops the fan-out:

```python
client.webhook_endpoints.update(endpoint.id, active=False)  # deaf, not gone
client.webhook_endpoints.delete(endpoint.id)  # gone
```

`delete()` stops the fan-out at once and **keeps the delivery record** — "why
did our integration stop hearing about faxes?" is answered by the deliveries
of the endpoint somebody removed. Both need `webhooks:write`, or `fax:write`
on a fax-account-scoped endpoint.

### Rotating the secret

```python
rotated = client.webhook_endpoints.rotate_secret(endpoint.id)

print(rotated.secret)  # the new one, once
print(rotated.secret_previous_expires_at)  # when the old one stops
```

A rotation does not replace the secret at once. It mints a new one and starts
a 24-hour clock: the PREVIOUS secret goes on signing until
`secret_previous_expires_at`, and during that window a delivery's header
carries two `v1` signatures, newest first. `webhooks.verify()` tries every one
of them, so a rotation costs you no deliveries as long as your own copy is
rolled before the deadline. Needs `webhooks:write`, or `fax:write` on a
fax-account-scoped endpoint.

### What we could not deliver

`client.webhook_deliveries` is evidence of failure, not a delivery history. A
delivery that reaches your endpoint leaves NO ROW: a row appears when an
attempt fails, moves along the retry ladder, and is removed the moment a
later attempt succeeds.

```python
    for delivery in client.webhook_deliveries.list(status="dead"):
        print(delivery.event_id, delivery.event_type, delivery.status_code)
```

So `status="dead"` is the query this collection exists for — what an outage
cost you, and the only place that list exists. `pending` is everything still
on the ladder. **There is no `delivered`**: the API answers 400 to it rather
than handing back an empty page. An empty page for either real status is the
good news.

Filter by `endpoint=` and `event_type=` too, and read one row with
`client.webhook_deliveries.get(delivery_id)`. The body that was POSTed is
never published here — only `payload_sha256`, the digest of the exact bytes
that were signed, so an integrator who kept what they received can prove it is
what was sent. Reading needs `webhooks:read`; a delivery borrows its
endpoint's reach, so a `fax:read` token sees the deliveries of
fax-account-scoped endpoints alone.

### Sending a test event

Check that your server receives and verifies our webhooks without waiting
for a real event:

```python
    test = client.webhook_endpoints.send_test(endpoint.id, type="fax.delivered")
    result = client.webhook_test_deliveries.wait(test)

    print(result.status)  # "delivered" or "failed"
    print(result.status_code, result.duration_ms, result.error)
    print(result.response_body)  # the first 1 KiB your server answered
```

The platform sends ONE test event to that endpoint, and to no other, the way
it sends a real one: signed, with the same headers, from the same addresses.
It is sent once and never retried. `type` is one the endpoint may receive, or
`webhook.test`, a plain ping; without it, the endpoint's first type is sent.
The body is the published example for that type, with a new `eventId`,
`test: true`, and the header `Ringivo-Webhook-Test: true`. **Its ids are
samples: answer 2XX and do no work.** A parsed message event says so as
`event.test` (see "Message events" below).

`send_test()` answers with the test's result, normally `pending`. When the
platform could not queue the test, the result already reads `failed`, with
`error` saying why. `wait()` returns such a result at once. Otherwise it reads
the test every `interval` seconds (default 2) until it is `delivered` or
`failed`. The platform marks a test with no result after 2 minutes as
`failed`, so the default `timeout` is 150 seconds; a result that arrives
after that replaces the `failed`, so a later `get()` can read `delivered`.
If the timeout runs out first, `wait()` raises `WebhookTestTimeoutError`;
its `delivery` is the last result it read, and `is_retryable()` is False for
it. The reads count against the API's general rate limit: when one is
refused with a 429 that carries `Retry-After`, `wait()` sleeps that long, or
`interval` if that is longer (never past the timeout), and reads again. Every other refusal, and a 429
after the timeout, is raised. An infinite `timeout` or `interval` is
refused with `ValueError`. A blank `type` (`""` or whitespace only) is
refused with `ValueError`: the API reads it as no type and would send the
endpoint's first type.

`result.endpoint_id` is the endpoint the test was sent to; the API always
sends it.

| Answer | Why | `retry_after` | `is_retryable()` |
|---|---|---|---|
| 409 | The endpoint is disabled. Enable it first. | None | False |
| 422 | `type` is not one this endpoint may receive. `errors[0].source` is `{"pointer": "/eventType"}`. | None | False |
| 429 | More than 5 tests a minute to this endpoint, 5 a minute from your account, or the API's general rate limit. | Seconds to wait | True |
| 503 | The platform could not check that limit. | Seconds to wait | True |

Each is an `ApiError`. **The client never sends a test again by itself**, and
the request carries no `Idempotency-Key`: each send is a new test. After a
429 or a 503 nothing was sent, so send again after `retry_after` seconds.

`client.webhook_test_deliveries.get(test_id)` reads one result, and
`list(endpoint=..., ids=[...])` lists the tests of the last 7 days, newest
first. Unlike a real delivery, a test that lands keeps its row. Sending needs
`webhooks:write` and reading needs `webhooks:read`, or `fax:write` and
`fax:read` on a fax-account-scoped endpoint.

## Customers

`client.customers` reads the businesses you sell to: list them, or read one.
These two reads need `customers:read`, and only a credential issued for your
whole reseller account can hold that scope. A credential issued for one
customer never carries it. `client.customers` also sets each customer's app
page, which the next section describes.

```python
    page = client.customers.list(code="jpz3k")
    for customer in page:
        print(customer.id, customer.name, customer.pbx, customer.effective_region)

    customer = client.customers.get("0198c4a1-7a10-7c3e-9d21-4f5a6b7c8d9e")
```

**A customer's `id` is what the rest of this client asks for.** Pass it as
`customer=` to `client.pbx.subscribers.list`, `client.pbx.devices.list` and
`client.pbx.call_records.list`, and to the fax-account calls:

```python
    for subscriber in client.pbx.subscribers.list(customer=customer.id):
        print(subscriber.user, subscriber.display_name, subscriber.kind)
```

The list is newest first. It walks by cursor, like every other list here.
`code=` finds the one customer whose code is exactly that value, and `ids=`
reads several customers by id in one request — the ids `list()` and `get()`
hand back. The two combine. A customer that is not on your account answers
404 on `get()`, the same as an id that names nothing.

When `customer.pbx` is False, the five phone-system fields —
`residential`, `call_limit`, `call_limit_external`, `transports` and
`provisioning_state` — are None. `transports` keeps the server's order,
because the order is the DNS preference.

## The app page in your customers' phone apps

An app page is one web page of yours, shown as an entry in the menu of the
iOS app, the Android app and the web phone. It has an address (`url`), a
menu label (`label`) and an icon (`icon`, a Material icon name). Set it for
a customer, and every user of that customer with no page of its own sees it,
unless your provider set a page for many customers, which outranks it. Set it for one
subscriber, and that page outranks the customer's for that user, which is
how you show a page to one user first.

```python
    client.customers.set_app_page(
        customer.id,
        url="https://app.example.com/phone",
        label="Missed calls",
        icon="call_missed",
    )

    # One user only:
    client.pbx.subscribers.set_app_page(
        subscriber.id, url="https://app.example.com/phone", label="Missed calls"
    )

    # A few seconds later: what the apps show, and where it comes from.
    page = client.customers.get_app_page(customer.id)
    print(page.effective.url if page.effective else None, page.source, page.complete)

    client.pbx.subscribers.clear_app_page(subscriber.id)  # back to the customer's page
```

**Your page signs its users in itself.** The apps load the address as you
set it and give your page nothing about the user. Use your own sign-in on
the page. Never put a secret in the address: anyone can read it. A value of
your own in it, such as your own customer id, is a hint only. To match a
signed-in user to a phone user, read `client.pbx.subscribers.list()`: each
subscriber has its extension, its email and its customer.

A set replaces the whole page and is safe to send again: send the same call
again after a 502 (the phone system failed part way;
`error.errors[0].meta["changedSettings"]` counts what was already changed)
or a 409 titled `Change in progress` (`is_retryable()` is False for that
409: "Retrying from a queue" says how to match it). The body is flat JSON,
and `icon` is left off when you pass none (the API then uses `open_in_new`).
A refused address or label is an `ApiError` with status 422 whose
`errors[0].source["pointer"]` names it (`/url`, `/label`), and nothing is
written: for `url`, an IP address as the host, a user name or password, and
`[` or `]` (also percent-encoded) are each refused, and the `detail` says
why.

**The answer of a set is an echo, not a read.** It is what was written:
`complete` is always True there, and `effective` is the page you sent. A
page your provider set for many customers (`source` `default`) outranks
yours, and only `get_app_page()` shows that. The phone system applies a
change a few seconds after it answers, so read the page a few seconds later
and compare `page` with what you sent: `complete` is False until the three
apps hold the same page.

`page` is the page set for that customer or subscriber itself, None when it
has none. `effective` is what the apps show, and `source` says where it
comes from (`subscriber`, `role`, `customer` or `default`). On a customer's
read, `roles` names the phone-system roles of the customer that have a page
of their own (`Office Manager`); it is None on every other answer. Setting
and clearing need `pbx-app-pages:write`, on a credential for your whole
account; reading needs `pbx-app-pages:read`.

## Call records, subscribers, devices and click-to-dial

`client.pbx` is your customers' phone systems: `pbx.subscribers` are every
extension on them — people AND machines — `pbx.devices` are the
registrations their phones have made, and `pbx.call_records` is the call
log. Reading needs `pbx-users:read` —
which covers subscribers AND their devices, because a registration is read
as part of the subscriber it belongs to — or `pbx-call-records:read` for
the call log, which is a separate scope because who called whom is a
different sensitivity from a directory.

```python
    for subscriber in client.pbx.subscribers.list(search="perkins"):
        print(subscriber.user, subscriber.display_name, subscriber.kind)

    for device in client.pbx.devices.list(subscriber=subscriber.id, registered=True):
        print(device.aor, device.user_agent)
```

**`kind` says what a subscriber is.** A phone system holds people and
machines: auto attendants, call queues, AI agents, the domain's settings
template. `kind` is `user` for a person, and otherwise one of
`auto_attendant`, `call_queue`, `ai_agent`, `conference`, `department`,
`site`, `ring_group`, `trunk`, `time_of_day`, `domain` or `system`. `system`
is any machine the platform has no word for yet — an unknown marker is
never read as `user`. `kind` is a plain `str`, so a word added later parses
as itself; read a word you do not know as `system`.

**For a click-to-call picker, ask for the people who have a phone:**

```python
    page = client.pbx.subscribers.list(kind="user", has_devices=True)
```

`kind=` takes one word, a comma list (`"call_queue,auto_attendant"`) or a
list of words; a word the API does not know is a 400 that names the
accepted words. `has_devices=False` asks for the subscribers with no
registered device. A subscriber's own devices are `subscriber.device_ids`.

**Every `/v1/pbx/` read is narrowed to your customers' phone systems**, and
there is no unscoped form. A credential that reaches no customer with a
phone system is refused with a 400 rather than handed an empty page, so
"nobody has a phone system yet" never reads as "nobody has any subscribers".

`subscribers.list(user=...)` is an EXACT extension — `101` does not match
`1010` — while `devices.list(subscriber=...)` and
`call_records.list(subscriber=...)` take a `subscribers` id. A device points
back at its subscriber as `device.subscriber_id`.

### The call log, one date range at a time

```python
    page = client.pbx.call_records.list(
        customer="0198c4a1-4d5e-7f60-a172-3c4d5e6f7081",
        started_after="2026-09-01T00:00:00Z",
        started_before="2026-09-30T23:59:59Z",
        direction="inbound",
    )

    for call in page:
        print(call.started_at, call.from_number, call.to_number, call.duration_seconds)
```

**The date range decides which months are read.** The phone system keeps
one table per month, so `started_after` and `started_before` choose which
are opened at all. Pass neither and you get the current and previous month
— not everything there is. A range wider than 13 months is refused with a
400, so a longer backfill is walked one window at a time.

Records the phone system marks hidden are **left out of the list and served
on a direct read** — the same asymmetry its own portal has. Ask for them
with `include_hidden=True`, or read one by id:

```python
call = client.pbx.call_records.get(call_id)  # served even if hidden
```

`call.direction` is `inbound`, `outbound` or `internal`, and
`call.disposition` is `answered` or `missed` — only `inbound` can be either.
The list filters on `direction` but not on disposition: read
`call.disposition` on each record instead. The phone system records ONE
integer carrying both, and an integer this API has no word for arrives as
its own digits in `direction` rather than as null, so match on the values
you know and let the rest fall through — the set is not closed.

`call.recording_status` says where the call's recording stands: `none`,
`processing`, `available` or `failed`. `available` means a recording is
held; it is not itself the audio. Fetch the call's captures with
`call_records.recordings(call.id)` — see
[Recordings and transcripts](#recordings-and-transcripts) below.
`call.transcript_status` does the same for the transcript, and is `None`
unless your credential holds `pbx-transcripts:read`.

`call.has_recording` is deprecated and reading it raises a `DeprecationWarning`. Read `recording_status` instead.

**A `*_number` field is E.164 or nothing.** `call.from_number`,
`call.to_number` and `call.dialed_number` carry `+14075550101` or `None` —
never an extension, a dial code or a star code; the console normalises and
then checks, so this client has nothing left to reshape. `from_number` is
the external party on an inbound call and the caller id sent on an outbound
one; `to_number` is the party actually dialled; `dialed_number` is what was
typed before the dial plan rewrote it. An extension is in
`call.from_extension`, `call.routed_by_extension` or
`call.answering_extension` instead.

#### Two tiers: standard, and extended behind a sparse fieldset

Every `list()` and `get()` response carries the **standard** tier — the
fields above, plus `tenant_id`, `domain`, `territory`, `release_code`,
`release_text` and `hidden`. The **extended** tier is the phone system's own
raw material, served only when you name it in `fields=`:

```python
    page = client.pbx.call_records.list(
        fields=["direction", "startedAt", "origCallId", "terminatedTo"],
    )
```

`fields=` is a JSON:API sparse fieldset, so it **narrows** rather than
adds: name every field you want, standard ones included, in the API's own
camelCase spelling — not this client's snake_case attribute names. Leave it
off and you get the standard tier alone; every extended attribute then
reads back `None`.

| Tier | Attributes |
|---|---|
| Standard (always served) | `direction`, `disposition`, `tenant_id`, `domain`, `territory`, `from_number`, `from_extension`, `from_name`, `to_number`, `dialed_number`, `routed_by_extension`, `answering_extension`, `started_at`, `answered_at`, `released_at`, `duration_seconds`, `talk_seconds`, `release_code`, `release_text`, `recording_status`, `transcript_status`, `has_recording` (deprecated), `hidden` |
| Extended (needs `fields=`) | `vendor_id`, `orig_call_id`, `term_call_id`, `by_action`, `terminated_to`, `codec`, `hostname`, `raw_from_uri`, `raw_from_user`, `raw_to_user`, `raw_request_user` |

`call.customer_id`, `call.from_subscriber_id` and `call.to_subscriber_id` come
off the `customer`, `fromSubscriber` and `toSubscriber` relationships — read-only
in every tier, and each `None` on a leg with no subscriber to point at, such
as an outside caller on an inbound call.

### Recordings and transcripts

```python
for recording in client.pbx.call_records.recordings(call.id):
    print(recording.id, recording.duration, recording.content_type, recording.content_url)

for transcript in client.pbx.call_records.transcripts(call.id):
    print(
        transcript.id, transcript.transcript_status
    )  # "available", "requested", "processing", ...
```

Both answer every **capture** of one call — a call can have more than one,
because a call can be recorded more than once — and
neither is paginated: this is the captures of one call, bounded by its two
legs, never a walk over a growing table, so there is no `after`/`before`
cursor and nothing beyond the tuple you get back.

`recording.content_url` is a signed, time-limited link minted fresh on every
call. Do not cache it past its `expires_at` or hand it to anyone else —
whoever holds the URL can fetch the audio with no further authorization.
A transcript has no link: read its words from `segments`.

**Save a recording with the extension its `content_type` names.** New
recordings are `audio/webm` (two-channel Opus: the first channel is the
call's first leg, the second the other party). Older ones may still be
`audio/wav`. Do not assume `.wav`.

`recording.call_record_id` and `transcript.call_record_id` name the ONE
call record the capture belongs to — the leg the phone system recorded. It
need not be the record you listed it through, and it is `None` when that
record is in a domain your credential cannot read or is not written yet.
`recording.recording_status` is always `available`, and
`transcript.transcript_status` uses the call record's vocabulary — branch on
it. The deprecated `transcript.status` differs from it in one case: after a
request that ended without words, `status` is `not_requested` (you may ask
again) and `transcript_status` is `failed`.

`transcript.channels` is a tuple of `TranscriptChannel` (`channel`, `party`,
`role`), and `segment.channel` is 0 or 1. `party` is an extension or an E.164
number; `role` is `caller` or `callee`, and `None` when the API does not know.
Which side is on which channel is NOT fixed, so read `channels` and never
assume channel 0 is the caller. `channels` is `None` where it is not served
(`transcripts()` and `request_transcript()`), `()` for a one-channel (mono)
recording, and only `transcript()` serves it. `transcript.status` is
deprecated and raises a `DeprecationWarning` on read; read `transcript_status`.

`transcripts()` answers one item per **recording**, not one per transcript
that exists: a capture with no words yet still appears, as a `Transcript`
with `transcript_status` of `none` or `requested`, no `segments` and no
`channels`, so you can tell "no transcript yet" from "no recording at all". Needs
`pbx-call-records:read` to fetch the call at all, and `pbx-transcripts:read`
— a separate grant, because the words of a call are searchable and cheap to
mine at scale in a way the call log itself is not — to see whether anyone
spoke.

#### Asking for a transcript, and reading its turns

```python
try:
    asked = client.pbx.call_records.request_transcript(call.id, recording.id)
except (TranscriptionCappedError, TranscriptRequestLimitedError) as error:
    print("try again in", error.retry_after, "seconds")

# later, or when the pbx.transcript.created webhook arrives:
transcript = client.pbx.call_records.transcript(call.id, recording.id)
for turn in transcript.segments or ():
    print(turn.speaker, turn.channel, turn.start, turn.text)
for side in transcript.channels or ():
    print(side.channel, side.party, side.role)  # 0 1001 caller
```

Both exception classes are importable from `ringivo`. `request_transcript()`
returns at once. A 202 is a `pending` transcript; a
capture already transcribed answers the `ready` one and starts nothing new,
so it is safe to repeat. It needs `pbx-transcripts:write`. The refusals are
typed: `RecordingAudioMissingError` (409 — no audio for that capture),
`TranscriptionCappedError` (429 — the daily budget is spent; it resets at
00:00 UTC) and `TranscriptRequestLimitedError` (429 — the call was asked
about too often, 3 times a day by default across all of its captures). Both
429s carry `retry_after` in seconds.

`transcript()` reads one capture with its `segments`, the turns of the
conversation, and its `channels`. Until the words are ready it is a 404 whose `code` says why:
`transcript_not_requested`, `transcript_pending` or `transcript_failed`.

#### Waiting for a recording: webhooks, or polling the status

A recording lands about a minute after the call ends, and a transcript
later still. There are two ways to learn that it is ready.

**Webhooks (preferred).** Subscribe an endpoint to
`pbx.recording.created` and `pbx.transcript.created` (see
[Webhook endpoints](#webhook-endpoints)). The event body names what arrived
but carries no link to it. Read its `callRecordId` and ask for the media:

```python
event = json.loads(request.body)  # after webhooks.verify()
if event["type"] == "pbx.recording.created":
    call_record_id = event["data"]["callRecordId"]
    if call_record_id is not None:
        recordings = client.pbx.call_records.recordings(call_record_id)
    else:  # the call record was not written yet: find it by call id
        page = client.pbx.call_records.list(call_id=event["data"]["callId"])
```

`callRecordId` and `contentType` are new in these payloads, so they are
**camelCase only**: they have no snake_case twin. The older members still
carry both spellings during the naming transition window (`callId` and
`call_id`, for example); read the camelCase ones.

**Polling.** If you cannot receive webhooks, read the call record again
until `recording_status` settles:

```python
    import time

    for _ in range(20):
        call = client.pbx.call_records.get(call.id)
        if call.recording_status != "processing":
            break
        time.sleep(30)

    if call.recording_status == "available":
        recordings = client.pbx.call_records.recordings(call.id)
    elif call.recording_status == "failed":
        ...  # not here 15 minutes after the call ended; treat it as lost
    else:
        ...  # "none": nothing was recorded
```

`failed` is not final: if a slow conversion completes later, the recording
lands, the status becomes `available` and `pbx.recording.created` is
sent as usual. Poll `transcript_status` the same way after
`request_transcript()`: it moves from `requested` to `processing` to
`available` or `failed`.

### Voicemail

```python
mailbox = client.pbx.voicemails.list(subscriber.id, state="new")
for voicemail in mailbox:
    print(voicemail.key, voicemail.from_number, voicemail.recorded_at, voicemail.transcript_status)

voicemail = client.pbx.voicemails.get(subscriber.id, mailbox[0].key)
if voicemail.transcript_status == "available":
    print(client.pbx.voicemails.transcript(subscriber.id, voicemail.key).text)
Path(f"{voicemail.key}.wav").write_bytes(client.pbx.voicemails.download(voicemail))
```

A voicemail lives under its subscriber, so every call names the subscriber
first; its id is from `client.pbx.subscribers`. `key` is the voicemail's
file name without `.wav`, and it does not change when the message is saved
or deleted. A copy that a forward put in a second mailbox has the same
`key` there, so name a voicemail by the subscriber AND the key.

**We keep no copy.** Every call reads the mailbox from the phone system, so
a list is what the mailbox holds now. When the phone system does not
answer, the call raises `ApiError` 503 with
`code == "voicemail_source_unavailable"` and `retry_after`; send it again
after that many seconds. `is_retryable()` is True for it.

`list()` is **not paged**: a mailbox is read whole, newest first, up to 200
messages in each state. `mailbox.truncated` is True when a state held more.
`state` is one word, a comma list or a list of words: `new`, `saved` and
`deleted` (in the trash, for one or two nights). None is all three. A list
item has no link: read one with `get()`.

`get()` answers `content_url`, a signed link to the `audio/wav` file for five
minutes. Every read makes a new link and an audit entry. `download()` follows the link with **no `Authorization`
header**, as `faxes.media()` does, so your token never travels with it.
`content_url` is left out of `repr()`. A 404 with
`code == "voicemail_not_found"` means the mailbox holds no voicemail with
that key now.

**The transcript.** `transcript()` reads our own transcript of the message
as a `VoicemailTranscript`: `text` is plain text with no speaker labels (a
voicemail is one speaker), and an empty string when nobody spoke;
`language` is a BCP 47 tag (`en-US`); `created_at` is when we made it. There
is one only when the voicemail's `transcript_status` is `available`; for
`none` the call raises `ApiError` 404 with
`code == "voicemail_transcript_not_found"`. A new message can be
transcribed about a minute after it was left, and the
`pbx.voicemail_transcript.created` webhook says when. The phone system's own
transcript is never served.

#### After a voicemail webhook: ask the server that has the change first

The `data` of each voicemail webhook (`pbx.voicemail.created`, `.saved`,
`.deleted`, `.purged` and `pbx.voicemail_transcript.created`) can carry
`pbxHost`, the phone system server that has the change first. Send it back, as
it is, as `pbx_host`:

```python
event = json.loads(request.body)  # after webhooks.verify()
if event["type"] == "pbx.voicemail.created":
    data = event["data"]
    voicemail = client.pbx.voicemails.get(
        data["subscriberId"], data["key"], pbx_host=data.get("pbxHost")
    )
```

`pbxHost` is a host name or `null`, and a body made before the API sent it has
no such member: read that as `null`, as `.get()` does here. `get()`,
`transcript()`, `save()` and `delete()` take `pbx_host`; None sends no
parameter. `download()` follows the link and needs none.

**You never need it.** With none, or an empty one, we ask the customer's primary
server. It chooses which server we ask first, and never what the answer is. A
host name that is not one of our servers now is ignored, so an old webhook
never makes a request fail. A value that is not one host name is refused with a
400: letters, digits, `.` and `-`, at most 253 characters.

`list()` does not take it: the list always reads the customer's primary server.
So for a moment after a save or a delete with `pbx_host`, the list can still
show the message where it was.

#### Saving and deleting a voicemail

```python
saved = client.pbx.voicemails.save(subscriber.id, voicemail.key)  # new or deleted -> saved
client.pbx.voicemails.delete(subscriber.id, voicemail.key)  # -> deleted (the trash)
```

`save()` moves a message to the saved folder, as the phone's own save does,
and restores a `deleted` one from the trash. `delete()` moves it to the
trash: its `state` becomes `deleted`, and the phone system removes it one or
two nights later. Until then, `save()` restores it. Nothing is removed at
once.

The API moves the message, then reads the mailbox again, and answers what
the mailbox shows: `save()` returns the `Voicemail` (as a list item: no
link, no turns) and `delete()` returns None. When the mailbox still shows
the message where it was, or the phone system did not answer, the call
raises `ApiError` 503 `voicemail_source_unavailable` with `retry_after`. Both
are safe to send again: a message already in the target state answers at
once. A 404 `voicemail_not_found` on a restore means the phone system has
already removed the message from the trash.

A call and its voicemail point at each other. `record.voicemail_key` is the
`key` to pass to `pbx.voicemails.get(record.to_subscriber_id, key)`; it is
None unless the call ended at a mailbox's voicemail recorder, and it is a
pointer, not a proof (a caller can hang up before the tone: the read raises
a 404 `voicemail_not_found`). `voicemail.call_record_id` is the id for
`pbx.call_records.get()`, and None when we hold no record of that call.

Reading needs `pbx-voicemails:read`; saving and deleting need
`pbx-voicemails:write`, which includes the read. A credential for one
customer can hold either.

### Shared contacts

A customer's shared contacts are the names its users' phone apps show for a
number.

```python
contact = client.pbx.contacts.create(
    customer=customer.id,
    first_name="Ada",
    last_name="Lovelace",
    work_number="+15105550119",
)

client.pbx.contacts.update(contact.id, mobile_number="+15105550142", email=None)

for known in client.pbx.contacts.list(customer=customer.id, number="+15105550142"):
    print(known.first_name, known.last_name)

client.pbx.contacts.delete(contact.id)
```

A contact has a first name or a last name, and up to four numbers in E.164:
`work_number`, `mobile_number`, `home_number` and `fax_number`. A name takes no
`<`, `>`, `"`, `=` or `\`, and no HTML character reference such as `&quot;`;
`O'Brien` and `Smith & Sons` are fine. `update()` changes only the fields you
pass, and `None` clears one. A contact that one user
keeps for itself is not on this list.

**A write answers with the contact as the phone system holds it**, so there is
no need to read it again. `list()` and `get()` follow the phone system a few
seconds behind: right after a `create()`, `get()` can raise a 404.

**To send one again**, call the same method. A 503 `phone_system_unavailable`
changed nothing. After no answer, or a 504 `destination_not_confirmed`, nobody
knows yet whether the change was applied. A `create()` is safe to repeat with its
key: pass your own `idempotency_key`, keep it with the job, and the second call
returns the contact that the first one added. With no key of yours each call has
a fresh one, and a second call can add the contact twice. A contact that is the
same in every name, every number and the email address as one that the customer
has is a 409 `contact_exists`. A 500 `internal_error` is refused again until the
API is repaired, so do not repeat it.

Reading needs `pbx-contacts:read`, and a change needs `pbx-contacts:write`. A
credential for one customer can hold either.

### Two kinds of timestamp, and why

A call record's `started_at`, `answered_at` and `released_at` are
`datetime`s. A user's and a device's timestamps are **`str`** — served
exactly as the phone system stores them, in a format the switch has never
published. Parsing them here would be a guess, and a wrong guess is silent:
an instant off by a time zone still looks like an instant. Read
`device.registered` rather than comparing `device.registration_expires_at`
yourself; the API derives that one for you.

### Click-to-dial

```python
placed = client.pbx.subscribers.call(subscriber.id, destination="+13025556789")

print(placed.id, placed.status)  # 0198c7f2-… requested
```

The phone system rings that subscriber's phone and connects it to
`destination`, so the call goes out as them rather than as you. Needs
`pbx-calls:write`.

The subscriber needs a registered device. One with no device, and the
domain template (`kind == "domain"`), is refused with a 422 titled
`Not Callable`; nothing is dialled. Any other `kind` may place a call.

The answer is a 202 and says exactly that much: the request was accepted
and handed to the phone system. Nothing here says a phone rang or anybody
answered, and `status` is `requested` — the only value this endpoint
publishes.

**The id you get back is not a call-record id, but it finds the call's
records.** It names the call on the phone system: it is the SIP call id the
call is placed under. A call record's own id comes from the switch's
call-detail row, so the two ids differ. Pass this id as `call_id=` to the
call-record list:

```python
    placed = client.pbx.subscribers.call(subscriber.id, destination="+13025556789")

    # Later, once the call has ended. With no range, only the current and
    # the previous month are searched.
    for record in client.pbx.call_records.list(call_id=placed.id):
        print(record.id, record.disposition, record.duration_seconds)
```

The call record appears once the call has ended.

**The date range still applies.** The call id is matched only inside the
months your range covers, and with no `started_after` or `started_before`
that is the current and the previous month. To find an older call, pass a
range that covers when it was placed. So an empty page means the call has
not ended yet, it was placed outside the range, or the id names no call. It
is never an error.

One call writes two records: by default the list returns the visible
dial-out record, and the hidden leg that rang the subscriber comes back
only with `include_hidden=True`.

**Retry only with the same key.** A call is undoable by nothing, so every
call carries an `Idempotency-Key`, and the API requires it (a request
without one is refused with a 400 `idempotency_key_required`). The client
makes a fresh key for each call when you do not pass one, and sends the
same key again on the one retry it makes by itself (after a 401). A second
`call()` with no key is a second phone call to a real person. If you
intend to **retry** a call whose answer you never saw — a timeout, a
dropped connection — pass your own key and reuse it. The API returns the
first call's 202, with the same id, dials nothing, and tells you it did:

```python
    placed = client.pbx.subscribers.call(
        subscriber.id,
        destination="+13025556789",
        idempotency_key="crm-task-8812-dial",
    )

    if placed.idempotent_replay:
        print("this call was already placed")
```

A key is 1 to 255 printable ASCII characters, and it belongs to this
endpoint and to the customer or tenant your credential acts for. The API
keeps it for at least 24 hours. The same key with a different request
(another destination, another subscriber) is refused with a 422
`idempotency_key_reused`. The same key while the first request still runs
is refused with a 409 `idempotency_key_in_use`; send it again after
`error.retry_after` seconds, with the same key — `is_retryable()` is True
for it (see [Retrying from a queue](#retrying-from-a-queue)). An empty key
is sent as given and refused with a 400 `idempotency_key_required`; only
`None` gets a fresh key. A key with a non-ASCII character never leaves the
client (httpx raises `UnicodeEncodeError`), and one with another character
that is not printable ASCII, or longer than 255, is a 400
`idempotency_key_invalid`. Nothing is dialled on these refusals, and only a
202 is kept against a key, so after a refusal the same key may be sent
again.

**A refused retry does not prove that nothing rang.** The API checks the
subscriber (404), your scope (403) and that the phone can be called (422
`Not Callable`) before it looks at the key. So if the first request placed
the call and the phone then went offline, the same-key retry gets the 422,
not the replay. Look at the call records before you conclude that no call
was made.

A **502** is the one refusal you can act on without checking: the phone
system said no or could not be reached, nothing was dialled, and the
status it answered with is in `error.errors[0].meta["vendor_status"]` — so
a refusal and an outage can be told apart before you try again.

Name a `caller_id` to present a different number — E.164 with or without
the `+`, or a ten-digit North American number — `auto_answer=True` to ask
the subscriber's own phone to go off-hook instead of ringing, and `device=`
to choose which of that subscriber's registrations the call is placed from.
The device must be that subscriber's own: one that is not is refused with a
422 and nothing is dialled, whether it belongs to somebody else or does not
exist, because the two must not be distinguishable from outside.

The answer echoes what was actually **sent to the phone system**, which is
not always what you typed — this platform stores every caller id as E.164
*without* the plus, so `caller_id="+14074366118"` comes back as
`placed.caller_id == "14074366118"`.

## Record a text you already sent

When your own system sends texts through your own messaging-provider
account, record each one so it shows in your staff's threads. The platform
sends nothing: the text already left, and the call files it in the
conversation with your label in front of it.

```python
from datetime import datetime, timezone

recorded = client.messages.record(
    from_="+14075550142",
    to="+13215550187",
    body="Reminder: Rex is due for his rabies booster on Oct 24.",
    sender_label="Appointment reminder",
    provider_message_id="01JC8ZA1F5T3R8C2P6M0L4JSWQ",  # your provider's id
    provider_part_ids=[
        "01JC8ZA1F5T3R8C2P6M0L4JSWQ"
    ],  # every part; a one-part text names its own id
    sent_at=datetime(2026, 10, 19, 15, 2, 44, tzinfo=timezone.utc),
    media_urls=[],  # up to 10 https links to media; sent as `mediaUrls`
    mark_conversation_read=False,
)
recorded.id, recorded.status, recorded.replayed
recorded.media  # each an OutboundMessageMediaItem(content_type, size)
```

- **Staff see `"<sender_label>: <body>"`.** A label is one line, has at
  least one visible character, and is 1 to 40 Unicode code points after its
  ends are trimmed. `record()` refuses a label that breaks the rule with
  `ValueError`, before any request; it never changes your label.
  `ringivo.sender_label(text)` makes a valid label from any text — a
  person's name, say — and raises `ValueError` only when nothing visible is
  left.
- **The provider message id is the dedupe key.** No `Idempotency-Key` is
  sent. A repeat with the same id and the same `from`, `to`, `body` and
  media count answers 200 with the first record (`replayed` is True); the
  same id with different content is a 409.
- **`media_urls` links to media of any type**: an image, a contact card
  (vCard), audio, video, a PDF or any other file, copied into the staff
  threads as you sent it. The limits are **at most 10 media items, at most
  10 MB each and at most 20 MB together**. The API refuses `text/plain` (put
  the text in `body`), a SMIL layout, HTML, XML, SVG and script, by the
  declared type and by the file's first bytes, with a 422. The answer
  describes each item in `recorded.media` by content type and size, never
  by your link.
- **Media is fetched during the call and never again**, so make new
  presigned links for each attempt. The API fetches all links at once and
  gives each one 10 seconds from the start of the call (redirects and DNS
  lookups included), then stores the media. It ends any request at
  30 seconds of its own time. `record()` waits at least 35 seconds
  (`RECORD_MIN_TIMEOUT_SECONDS`) whatever the client's own timeout is: the
  API's cut plus a margin, because the client's clock starts first. So you
  always get the API's own answer. A client that gives up sooner can abandon
  a record that is about to succeed; its retry is answered 200, with no
  second fetch. The floor is the wait for the answer (the read timeout).
  With an `httpx.Timeout`, the read timeout is raised and the others are
  kept.
- **If any link fails, nothing is stored.** The `ApiError` names the link in
  `error.errors[0].source["pointer"]` (`/data/attributes/mediaUrls/<index>`)
  and the reason in `error.code`:

  | Status | `error.code` | What happened | What to do |
  |---|---|---|---|
  | 422 | `media_rejected` | The link, or what it served, can never be used. | Fix the link. Do not retry it unchanged. |
  | 504 | `media_timeout` | The link did not finish within 10 seconds of the call. | Retry after `error.retry_after`, with a new link. |
  | 502 | `media_unreachable` | Its host answered 5xx, refused the connection, or does not resolve. | Retry after `error.retry_after`, with a new link. |
  | 503 | `media_store_unavailable` | The platform could not keep the media right now. | Retry after `error.retry_after`. |

  `is_retryable()` is True for the last three. When your links pass 20 MB
  together (counted after any decompression), the API stops downloading and
  answers 422 `media_rejected` with the pointer `/data/attributes/mediaUrls`:
  the list, not one link.
- **Refused before any request** (`ValueError`): an empty provider id or
  part-id list, a `sent_at` with no time zone, neither a body nor a media
  link, more than ten links, a link that is not `https`, a label that
  breaks the rule. None of these is worth retrying.
- **`mark_conversation_read=True`** marks the staff threads read — for a
  reply a person typed in your own inbox. The default leaves them as they
  were.

The API also limits the label, `": "` and the body together to 1024 code
points; a longer text is a 422. Only a text from one of your numbers on your
own provider account can be recorded. No `message.sent` event is raised for
a recorded text, but its delivery reports raise `message.delivered` and
`message.failed` with `source: recorded`.

## Read the texts sent to your numbers

`client.inbound_messages` reads every text message (SMS or MMS) somebody sent
to one of your text-enabled numbers, newest first. It needs `numbers:read`
or `numbers:messaging`.

```python
page = client.inbound_messages.list(
    number="+13215550101",  # your number: the one it was sent TO
    received_after="2026-09-01T00:00:00Z",
)
for message in page:
    print(message.from_, message.kind, message.body, message.received_at)

if page.next_cursor:
    page = client.inbound_messages.list(number="+13215550101", after=page.next_cursor)

if page:  # a page can be empty
    message = client.inbound_messages.get(page[0].id)
```

- **This is the polling half of a pair.** The other half is the
  `message.received` webhook (see "Message events" below). Read this
  collection to catch up on what you missed while your endpoint was down,
  or instead of a webhook when you have no public callback URL. The event's
  `message.id` is the id `get()` takes.
- **Filters:** `number`, `from_`, `kind` (`sms` or `mms`),
  `received_after`, `received_before` (both ends inclusive; a value that is
  not a date matches nothing) and `ids` (a list). Pages walk with `after` /
  `before` and `page_size`, as on every list here.
- **`received_at` is when the message was sent**, and the date filters match
  it. `created_at` is when the platform stored it.
- **Media items are described**: `media` holds `InboundMessageMediaWithLink`
  items, with the members `content_type`, `filename`, `size`, `content_url`
  and `expires_at`. `size` is in bytes; `filename` is the name the sender's
  carrier gave the item, or `None`. `body` is `None` for an MMS with no
  caption. The class is a subclass of `InboundMessageMediaItem`, so code that
  names that class still works.

### Downloading the media of a received MMS

When the platform holds the file, a media item carries `content_url`: a link
on your API host that downloads the file. It works for five minutes, until
`expires_at`. `download_media()` follows the link and returns the bytes:

```python
message = client.inbound_messages.get(message_id)
for item in message.media:
    if item.content_url is None:
        continue  # we do not hold this file: ask your messaging provider
    content = client.inbound_messages.download_media(item)
    print(item.content_type, item.filename, len(content))
```

- **The download sends no `Authorization` header.** The link is the
  authorization, and your token never travels with it. This is the same path
  `faxes.media()` uses.
- **Every read makes new links.** Read the message again for a fresh link.
  Do not keep a link past `expires_at`, and do not give it to anyone. Do not
  change it: the signature covers the whole URL.
- **`content_url` and `expires_at` are `None` when the platform does not hold
  the file**: the number is not connected to your phone system, the item is
  the message's text, or the file was not kept (for example, it is larger
  than 10 MB). For a customer-scoped credential they are also `None` when
  the file was kept for another customer or for your pool. Your messaging
  provider has those files. `download_media()` refuses such an item with
  `ValueError`, and sends no request.
- **Refusals are `ApiError`s.** A 403 means the link expired or was changed:
  read the message again. A 404 `not_found` means the platform no longer
  holds the file. Downloads count against the API rate limit (60 requests a
  minute from one client address): a 429 carries `retry_after`. For a client
  credential, that limit is shared with your other API calls.
- **`repr()` leaves out `content_url`**, so logging an item or a message
  does not write a working link into your logs. Read the attribute when you
  need it.
- **`message.received` webhook items have no link**, because a webhook body
  can reach your logs and a retry can arrive hours later. Read the message
  with `client.inbound_messages.get(event.message.id)` to download its
  media. `download_media()` refuses a webhook item with `TypeError`.
- The file name the download answers with is not the sender's; use the
  item's `filename`. It comes from the sender's carrier, so never use it as
  a path on your disk as it is. Pick a file extension from `content_type`.

## The name people see when your number calls

`client.phone_numbers.set_outbound_caller_name()` sets the name that people
see when one of your numbers calls them (CNAM), and
`remove_outbound_caller_name()` removes it. Both return None and need
`numbers:update`, a scope that does nothing else.

```python
    client.phone_numbers.set_outbound_caller_name(number_id, name="Harbor Dental")

    number = client.request("GET", f"/v1/phone-numbers/{number_id}").json()["data"]
    print(number["attributes"]["outboundCallerName"]["name"])  # HARBOR DENTAL
```

This client has no method that reads a number, so the read above uses
`client.request()`. It needs `numbers:read`. `name` is None when the number has
no saved name.

- **The rules for a name:** 1 to 15 characters; letters, digits, spaces and the
  marks `. , & - '`; at least one letter. Spaces at either end are removed, two
  or more spaces together become one, and a curly apostrophe becomes a straight
  one. We save capital letters, because phones show capital letters. Another
  name is an `ApiError` 422 on `/name`.
- **A number on your own carrier and a number that has text messaging only
  cannot have a name:** an `ApiError` 409 with `code`
  `outbound_caller_name_not_available`. A toll-free number can have one. A
  remove is never refused this way.
- **The name stays on the number** when you take the number back from its
  customer or assign it to another customer.
- Both are safe to send again: the name that the number has changes nothing,
  and a remove returns None also when the number had no name.
- A credential issued for one customer cannot set or remove the name (403).

## The async client

`AsyncRingivo` is the same client for programs already running on asyncio.
The constructor is identical, every method is awaited, and `async with`
replaces `with`:

```python
import asyncio
from pathlib import Path

from ringivo import AsyncRingivo


async def main():
    async with AsyncRingivo(
        base_url="https://api.yourprovider.example",
        client_id="0198c4a1-1f2e-7a3b-9c40-5f6e7d8a9b01",
        client_secret="9tK2xr4mQ7vBnZ1sD5hL0pWfC8jY3aE6",
        tenant="0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8",
        scopes=["fax:read", "fax:write"],
    ) as client:
        fax = await client.faxes.send(
            fax_account="0198c4a1-3c4d-7e5f-9061-2b3c4d5e6f70",
            to="+13025556789",
            file=Path("chart-4471.pdf"),
        )

        terminal = {"delivered", "partial", "cancelled", "failed"}
        while fax.status not in terminal:  # a rendered PDF needs one of these
            await asyncio.sleep(5)
            fax = await client.faxes.get(fax.id)

        if fax.status == "delivered":
            pdf = await client.faxes.media(fax.id)


asyncio.run(main())
```

Outside a context manager, release the connections with `await
client.aclose()` — the async spelling of `close()`.

Everything else reads the same. The exceptions are the same classes, the
returned `Fax`, `FaxPage` and `MediaLink` are the same frozen dataclasses,
and `webhooks.verify()` is the same function: it is pure computation with no
network, so there is nothing to await.

## Verify a webhook

Every delivery carries a `Ringivo-Signature` header. Check it before you
trust the body — this needs no client and no network:

```python
from ringivo import SignatureVerificationError, webhooks


@app.post("/hooks/fax")
def receive(request):
    try:
        webhooks.verify(
            request.body,  # the RAW bytes
            request.headers[webhooks.SIGNATURE_HEADER],
            secret="whsec_...",
        )
    except SignatureVerificationError:
        return Response(status=400)

    event = json.loads(request.body)
    ...
    return Response(status=202)
```

Two rules decide whether this works:

- **Give it the raw body.** Parsing the JSON and re-encoding it before
  verifying will fail, and correctly so — key order, escaping and number
  formatting are free choices no two encoders make alike. Reach for your
  framework's raw-body accessor.
- **Answer any 2XX to accept.** Deliveries are at-least-once: dedupe on
  `event_id`, because a retry carries the same one.

`verify()` returns None and raises `SignatureVerificationError` on any
failure — a stale timestamp, the wrong secret, a malformed header. During a
secret rotation the header carries two signatures and either secret
verifies, so a rotation costs you no deliveries.

## Message events

`message.received` describes a text somebody sent TO one of your numbers.
`message.sent`, `message.delivered` and `message.failed` describe a text
sent FROM one of your numbers. Verify the raw body, decode it yourself, then
parse it. `parse_message_event()` returns a `MessageEvent`: one class per
event type, named after it, or `UnknownMessageEvent`. The TypeScript client
uses the same names.

| Variant | `type` | `message` |
|---|---|---|
| `MessageReceivedEvent` | `"message.received"` | `MessageReceivedEventData` |
| `MessageSentEvent` | `"message.sent"` | `OutboundMessageEventData` |
| `MessageDeliveredEvent` | `"message.delivered"` | `OutboundMessageEventData` |
| `MessageFailedEvent` | `"message.failed"` | `MessageFailedEventData`: the outbound members plus `failure_cause` |
| `UnknownMessageEvent` | `None` | none: it has no `message` member |

```python
import json

from ringivo import (
    MessageDeliveredEvent,
    MessageFailedEvent,
    MessageReceivedEvent,
    MessageSentEvent,
    SignatureVerificationError,
    UnknownMessageEvent,
    webhooks,
)


@app.post("/hooks/messages")
def receive(request):
    try:
        webhooks.verify(
            request.body, request.headers[webhooks.SIGNATURE_HEADER], secret="whsec_..."
        )
    except SignatureVerificationError:
        return Response(status=400)

    event = webhooks.parse_message_event(json.loads(request.body))

    if event.test:  # a test event: its message is a sample, so do no work
        return Response(status=204)

    match event:
        case MessageReceivedEvent(message=message):  # somebody texted one of your numbers
            print(message.from_, "wrote to", message.to, ":", message.body)
        case MessageSentEvent(message=message):  # a text from you was sent
            if message.source == "phone_system" and message.sent_by is not None:
                print(message.sent_by.name, "replied:", message.body)
        case MessageDeliveredEvent(message=message):  # the recipient's carrier took it
            print("delivered:", message.id)
        case MessageFailedEvent(message=message):  # a text from you did not arrive
            print("failed:", message.failure_cause)  # an unknown cause is still a failure
        case UnknownMessageEvent():
            pass  # not a message event: accept it and ignore it

    return Response(status=204)
```

- **Check `event.test` first.** It is True on a test event, sent by
  `webhook_endpoints.send_test()` or "Send test event". Its `message` is
  the published sample for its type, so every id in it is illustrative:
  answer 2XX and do no work. Every variant has `test`, the
  `UnknownMessageEvent` too (the `webhook.test` ping parses as one). It is
  True only when the body's `test` member is the JSON `true`; a missing
  member or any other value reads False, and the parse still never raises.
  A test also carries the header `Ringivo-Webhook-Test: true`.
- **Each variant has only its own members.** `MessageReceivedEventData` has
  no `source`, `status`, `sent_by`, `sent_at`, provider ids or
  `failure_cause`. `OutboundMessageEventData` has no `received_at` and no
  `failure_cause`. `MessageFailedEventData` is a subclass of
  `OutboundMessageEventData` that adds `failure_cause`. Code that reads
  `sent_by` off a received text fails in the type checker, so it cannot
  take a customer's text for a staff reply.
- **Narrow on `type`, `isinstance()` or `match`.** `type` is a `Literal`, so
  `if event.type == "message.sent":` narrows to `MessageSentEvent`, each
  other type narrows to its own class, and `if event.type is None:` narrows
  to `UnknownMessageEvent`. Annotate a
  handler that takes any of them with `MessageEvent`.
  `INBOUND_MESSAGE_EVENT_TYPES` and `OUTBOUND_MESSAGE_EVENT_TYPES` still
  hold the type names, but a check against a set does not narrow.
- **An unknown `type` is not an error.** Another event, a message event this
  release does not know yet, or a body that is not a JSON object parses as
  `UnknownMessageEvent`. Its `type` is `None`; the type that arrived is
  `event.raw.get("type")`, and `event.raw` is `{}` when the body was not a
  JSON object. It has no `message`: reading `event.message` before you
  narrow raises `AttributeError`. Accept the delivery and ignore it.
- **The parse never raises on content.** A member that is missing or of the
  wrong type reads `None`, and the whole body stays on `event.raw` — the
  same rule as every model here. Decide for yourself which `None` you
  cannot work without (for example, no `message.provider_message_id`).
- **`failure_cause` is a member of `message.failed` only**, read from
  `failure.cause`. It is typed `FailureCause | str | None`: `FailureCause`
  is a `Literal` of the causes the API documents today, and
  `webhooks.FAILURE_CAUSES` is the same values as a `frozenset`. The API
  can add causes, and a cause this release does not know still arrives, as
  a plain `str`. **Treat a cause you do not know as a failure.** The seven
  causes are `provider_refused`, `provider_unreachable`, `send_interrupted`,
  `opted_out`, `no_send_key`, `media_unavailable` and `undelivered`.
  `send_interrupted` means the send was interrupted before the carrier
  confirmed it: treat the text as not sent (rarely, it may still arrive).
  The platform never sends it again.
- **`source` is a string, not an enum**: the API can add values, and a
  value this release does not know still reaches you.
- **`sent_by`** is set only for a staff reply (`source == "phone_system"`),
  and its `name` can be `None`. For a message the provider never accepted,
  **`sent_at`, `provider_message_id` and `provider_part_ids` are `None`**.
  The provider ids are set only on your own provider account; on any other
  account both are `None`. `provider_part_ids` is `None` exactly when
  `provider_message_id` is `None`, and never `()`.
- **On `message.received`**, `message.id` is the id
  `client.inbound_messages.get()` takes, and `received_at` is when it was
  sent.
- **Media items are described, never linked.** On `message.received`,
  `media` holds `InboundMessageMediaItem(content_type, filename, size)`. To
  download one, read the message with `client.inbound_messages.get()` (see
  "Downloading the media of a received MMS" above). On
  the three outbound events it holds
  `OutboundMessageMediaItem(content_type, size)`, with no filename. `size`
  is in bytes.
- **A redelivery carries the values its event was built with.** An event
  built before the API's 0.23.0 messaging change still has the old values
  when it is delivered again: `bytes` and `encoding` on a media item (`size`
  then reads `None`; the old members stay on `raw`), the causes
  `outcome_unknown` and `submission_interrupted` (they arrive as plain
  strings; treat them as `send_interrupted`), and `providerPartIds: []`
  (reads `()`).
- Deliveries are at least once, and the three outbound events can arrive
  in any order. Dedupe on `event.event_id`, or on the pair
  (`message.id`, `event.type`). Never on the message id alone: that would
  drop the `message.delivered` or `message.failed` that follows the
  `message.sent` of the same message.

## When something is refused

```python
from ringivo import ApiError, AuthenticationError

try:
    client.faxes.send(fax_account=account_id, to="not-e164", file=pdf)
except ApiError as error:
    error.status_code  # 422
    error.code  # "validation_failed" — the vocabulary to branch on
    error.errors[0].detail  # "The to field format is invalid."
    error.errors[0].source  # {"parameter": "to"}
```

`AuthenticationError` (a subclass) means the credential itself was refused —
the client had already replaced its token and retried once by then.
`error.retry_after` is the seconds a `Retry-After` header asked you to wait,
or `None` when the server did not say. Three transcript refusals have
subclasses of their own: `RecordingAudioMissingError`,
`TranscriptionCappedError` and `TranscriptRequestLimitedError`.
Connection failures, timeouts and TLS errors are httpx's own exceptions and
are deliberately not wrapped.

### Retrying from a queue

The client never retries a call by itself (apart from re-minting a token
once on a 401, and `webhook_test_deliveries.wait()`, which sleeps through a
429 with `Retry-After` while it polls): a retry belongs in your own durable queue, not in a sleep
that blocks your worker. `ringivo.is_retryable(error)` is the API's retry
contract — True for no answer (an `httpx.TransportError`, except the
`UnsupportedProtocol` and `LocalProtocolError` this client caused), for
408, 429 and every 5xx but a 500 whose `code` is `internal_error`, and for a
409 whose `code` is `idempotency_key_in_use`. False for every other refusal (400, 401, 403,
404, every other 409, 422): the same request gets the same answer until
something changes first. Fix the request for a 400, another 409 or a 422 —
never retry those unchanged. A 401, 403 or 404 can be an account setting
that is fixed later, such as a missing scope. A queue may retry those
slowly, after the change.

**One 409 is transient and carries no `code`:** the app page's
`Change in progress`, which says another change of the same page is
running. `is_retryable()` is False for it, because a 409 with no code is
told apart only by its title. Match
`error.status_code == 409 and error.errors and error.errors[0].title == "Change in progress"`,
and send the same call again after a few seconds.

**Retry with the same `Idempotency-Key`.** For `faxes.send()` and
`pbx.subscribers.call()`, a retry is safe only when it sends the key the
first attempt sent: pass your own `idempotency_key` and keep it with the
queued job. A 409 `idempotency_key_in_use` means the first request with
that key still runs. Send the same request with the same key after
`retry_after`, and you get the first request's answer. A new key can send
the fax or ring the phone a second time.

```python
import httpx

from ringivo import ApiError, is_retryable

try:
    client.messages.record(...)
except ValueError:
    queue.give_up()  # refused before sending: fix the call
except (ApiError, httpx.TransportError) as error:
    if is_retryable(error):
        # Unchanged means the same idempotency key too, for a send or a call.
        wait = getattr(error, "retry_after", None)  # seconds the server asked for, or None
        queue.retry_later(seconds=wait or your_backoff(attempt))
    elif (
        isinstance(error, ApiError)
        and error.status_code == 409
        and error.errors
        and error.errors[0].title == "Change in progress"
    ):
        queue.retry_later(seconds=5)  # an app page change is still running
    elif isinstance(error, ApiError) and error.status_code in (401, 403, 404):
        # An account setting, such as a missing scope: retry slowly, and
        # alert someone to fix it.
        queue.retry_later(seconds=your_slow_backoff(attempt))
    else:
        queue.give_up()  # 400, 422, any other 409: never retry unchanged
```

`retry_after` is set from a `Retry-After` header in either of its forms;
when it is `None`, use your own backoff.

## What is in the box

| | Scope | |
|---|---|---|
| `Ringivo(base_url, client_id, client_secret, *, tenant, customer=None, scopes=None, timeout=30.0)` | — | The client. A context manager, or call `close()`. `tenant` is required. `scopes` is spelled as a keyword but required too — an empty one raises. `timeout` is seconds or an `httpx.Timeout`. |
| `AsyncRingivo(…same arguments…)` | — | The asyncio twin. An async context manager, or await `aclose()`. Every method below is awaited. |
| `client.faxes.send(*, fax_account, to, file=…\|urls=…, …)` | `fax:write` | Send one fax. Returns the accepted `Fax`. |
| `client.faxes.get(fax_id, *, include=None)` | `fax:read` | One fax, complete. |
| `client.faxes.list(*, filters…, after=None, before=None, page_size=None)` | `fax:read` | A `FaxPage`: iterable, with `next_cursor`. Default page size 25, ceiling 100. |
| `client.faxes.cancel(fax_id)` | `fax:write` | Withdraw a fax before it is answered. |
| `client.faxes.media(fax_id, *, format="pdf")` | `fax:read` | The document's `bytes`. |
| `client.faxes.media_link(fax_id, *, format="pdf")` | `fax:read` | The URL and its expiry, as a `MediaLink`. |
| `client.faxes.thumbnail_link(fax_id)` | `fax:read` | The first-page preview (a PNG): its URL and expiry, as a `MediaLink`. |
| `client.fax_accounts.list(*, customer=None, status=None, after=None, before=None, page_size=None)` | `fax:read` | A `FaxAccountPage`: iterable, with `next_cursor`. |
| `client.fax_accounts.get(fax_account_id)` | `fax:read` | One `FaxAccount`. |
| `client.fax_accounts.numbers(fax_account_id)` | `fax:read` | Every `FaxAccountNumber` routed to it, all pages walked. |
| `client.fax_accounts.create(*, customer, name, header_text=…, default_from_e164=…, retention_days=…, retention_pages=…)` | `fax-accounts:write` | Open an account for a customer. |
| `client.fax_accounts.update(fax_account_id, *, name=…, header_text=…, default_from_e164=…, retention_days=…, retention_pages=…, status=…)` | `fax-accounts:write` | A sparse PATCH: only what you pass. |
| `client.fax_accounts.delete(fax_account_id)` | `fax-accounts:write` | Delete the account and its pages. 409 while numbers route to it. |
| `client.fax_account_users.list(*, fax_account=None, user=None, after=None, before=None, page_size=None)` | `fax:read` | A `FaxAccountUserPage` of grants: iterable, with `next_cursor`. The two filters are "who can see this account?" and "what can this person see?". |
| `client.fax_account_users.get(fax_account_user_id)` | `fax:read` | One `FaxAccountUser`. |
| `client.fax_account_users.create(*, fax_account, user)` | `fax-accounts:write` | Grant this user access to this account's content. Both are required; neither can be changed afterwards. |
| `client.fax_account_users.delete(fax_account_user_id)` | `fax-accounts:write` | Withdraw the grant. The only way to undo one — there is no update route. |
| `client.webhook_endpoints.list(*, scope_type=None, scope_id=None, active=None, after=None, before=None, page_size=None)` | `webhooks:read` | A `WebhookEndpointPage`: iterable, with `next_cursor`. A `fax:read` token sees fax-account-scoped rows only. |
| `client.webhook_endpoints.get(webhook_endpoint_id)` | `webhooks:read` | One `WebhookEndpoint`. `secret` is always None here. |
| `client.webhook_endpoints.create(*, url, scope_type, scope_id, events, active=…)` | `webhooks:write` | Register an endpoint. `events` is required and must name at least one type. The only answer that carries the signing secret — store it. `fax:write` for a `fax_account` scope. |
| `client.webhook_endpoints.update(webhook_endpoint_id, *, url=…, events=…, active=…)` | `webhooks:write` | A sparse PATCH: only what you pass. The event list replaces the old one and must still name at least one type; `None` is never sent. The scope cannot change. |
| `client.webhook_endpoints.delete(webhook_endpoint_id)` | `webhooks:write` | Remove it. The fan-out stops; the deliveries stay. |
| `client.webhook_endpoints.rotate_secret(webhook_endpoint_id)` | `webhooks:write` | Mint a new secret and start the 24-hour grace window. |
| `client.webhook_deliveries.list(*, endpoint=None, event_type=None, status=None, after=None, before=None, page_size=None)` | `webhooks:read` | A `WebhookDeliveryPage` of what is still owed or was given up on. `status="dead"` is the one to ask after an outage. |
| `client.webhook_deliveries.get(webhook_delivery_id)` | `webhooks:read` | One `WebhookDelivery`. |
| `client.webhook_endpoints.send_test(webhook_endpoint_id, *, type=None)` | `webhooks:write` | Send one test event to the endpoint. Returns its `WebhookTestDelivery` (a 202), normally `pending`. Never sent again by the client. |
| `client.webhook_test_deliveries.list(*, endpoint=None, ids=None, after=None, before=None, page_size=None)` | `webhooks:read` | A `WebhookTestDeliveryPage` of the tests of the last 7 days, newest first. |
| `client.webhook_test_deliveries.get(webhook_test_delivery_id)` | `webhooks:read` | One `WebhookTestDelivery`: `pending`, `delivered` or `failed`. |
| `client.webhook_test_deliveries.wait(test, *, interval=2.0, timeout=150.0)` | `webhooks:read` | Re-read a test until it is not `pending`, sleeping through a 429 with `Retry-After`. Raises `WebhookTestTimeoutError` when the timeout runs out. |
| `client.customers.list(*, ids=None, code=None, after=None, before=None, page_size=None)` | `customers:read` | A `CustomerPage`, newest first: iterable, with `next_cursor`. `ids=` reads several customers by id in one request — the ids `list()` and `get()` hand back — and combines with `code=`. A customer's `id` is what `client.pbx.*.list(customer=...)` takes. |
| `client.customers.get(customer_id)` | `customers:read` | One `Customer`. A customer that is not on your account is a 404, not a 403. |
| `client.customers.set_app_page(customer_id, *, url, label, icon=None)` | `pbx-app-pages:write` | Set or replace the customer's app page: the menu entry its users' phone apps show. Returns the `AppPage` as written. Safe to send again. |
| `client.customers.get_app_page(customer_id)` | `pbx-app-pages:read` | The customer's `AppPage`: its own `page` (None when none), the `effective` page with its `source`, and the `roles` that have a page of their own. |
| `client.customers.clear_app_page(customer_id)` | `pbx-app-pages:write` | Remove the customer's app page. 204 also when there was none. |
| `client.pbx.contacts.list(*, customer=None, search=None, number=None, after=None, before=None, page_size=None)` | `pbx-contacts:read` | A `PbxContactPage` of shared contacts, by last name: iterable, with `next_cursor`. `number` finds who a number belongs to; `search` is a part of the name or email address. A few seconds behind the phone system. |
| `client.pbx.contacts.get(contact_id)` | `pbx-contacts:read` | One `PbxContact`. |
| `client.pbx.contacts.create(*, customer, first_name=None, last_name=None, email=None, work_number=None, mobile_number=None, home_number=None, fax_number=None, idempotency_key=None)` | `pbx-contacts:write` | Add a contact to one customer's list, and return it as the phone system holds it. Sends an `Idempotency-Key` (yours, or a fresh UUID). 409 `contact_exists` when the same contact is there. |
| `client.pbx.contacts.update(contact_id, *, …)` | `pbx-contacts:write` | Change the fields you pass; `None` clears one. Returns the `PbxContact` as the phone system holds it. |
| `client.pbx.contacts.delete(contact_id)` | `pbx-contacts:write` | Delete the contact. Returns None (204); a second delete is a 404. |
| `client.pbx.subscribers.list(*, customer=None, user=None, search=None, kind=None, has_devices=None, after=None, before=None, page_size=None)` | `pbx-users:read` | A `PbxSubscriberPage`: iterable, with `next_cursor`. `user` is an EXACT extension; `search` is the directory search box; `kind` is one word, a comma list or a list of words; `has_devices` narrows to subscribers with (or without) a device. |
| `client.pbx.subscribers.get(subscriber_id)` | `pbx-users:read` | One `PbxSubscriber`. A subscriber you cannot reach is a 404, not a 403. |
| `client.pbx.subscribers.call(subscriber_id, *, destination, caller_id=None, auto_answer=False, device=None, idempotency_key=None)` | `pbx-calls:write` | Ring this subscriber and dial `destination`. Returns the accepted `PbxCall` — a 202, an `Idempotency-Key` on every request (yours, or a fresh UUID), and an id that names the call on the phone system rather than a call record. Pass that id to `call_records.list(call_id=...)` once the call has ended. |
| `client.pbx.subscribers.set_app_page(subscriber_id, *, url, label, icon=None)` | `pbx-app-pages:write` | Set or replace one subscriber's app page; it outranks the customer's. Returns the `AppPage` as written. Safe to send again. |
| `client.pbx.subscribers.get_app_page(subscriber_id)` | `pbx-app-pages:read` | The subscriber's `AppPage`; `source` is `subscriber`, `role`, `customer` or `default`. |
| `client.pbx.subscribers.clear_app_page(subscriber_id)` | `pbx-app-pages:write` | Remove the subscriber's own page; it then gets the customer's. |
| `client.pbx.devices.list(*, customer=None, subscriber=None, registered=None, after=None, before=None, page_size=None)` | `pbx-users:read` | A `PbxDevicePage`. `subscriber` is a `subscribers` ID, not an extension. |
| `client.pbx.devices.get(pbx_device_id)` | `pbx-users:read` | One `PbxDevice` — one registration, not one handset. |
| `client.pbx.call_records.list(*, customer=None, started_after=None, started_before=None, direction=None, fields=None, subscriber=None, call_id=None, include_hidden=None, after=None, before=None, page_size=None)` | `pbx-call-records:read` | A `CallRecordPage`, newest first. The date range decides which months are read; no range means the current and previous one. `fields=` asks for the extended tier — a sparse fieldset, so it narrows rather than adds. `call_id` finds the records that carry one call id — a `subscribers.call()` id, a leg's SIP Call-ID, or a recording webhook's `callId` — matched only inside the range's months. |
| `client.pbx.call_records.get(call_record_id)` | `pbx-call-records:read` | One `CallRecord`. A hidden record IS served here. |
| `client.pbx.call_records.recordings(call_record_id)` | `pbx-call-records:read` | Every capture of that call, as a plain `tuple[Recording, ...]` — NOT paginated: this is the captures of one call, not a walk over a table. Each `Recording.content_url` is a freshly minted, short-lived link. |
| `client.pbx.call_records.transcripts(call_record_id)` | `pbx-call-records:read` + `pbx-transcripts:read` | One `Transcript` per capture — `transcript_status` `none` or `requested` and no `segments` for one with no words yet. Also NOT paginated. |
| `client.pbx.call_records.transcript(call_record_id, recording_id)` | `pbx-call-records:read` + `pbx-transcripts:read` | One `Transcript`, with its `segments` and `channels`. A 404 `code` says whether it was not requested, is pending, or failed. |
| `client.pbx.call_records.request_transcript(call_record_id, recording_id)` | `pbx-call-records:read` + `pbx-transcripts:write` | Ask for one capture's transcript. Returns the `requested` (202) or `available` (200) `Transcript`. Safe to repeat. |
| `client.pbx.voicemails.list(subscriber_id, *, state=None)` | `pbx-voicemails:read` | One mailbox as a `VoicemailList`, newest first: iterable, NOT paged, with `truncated`. `state` is one word, a comma list or a list of words (`new`, `saved`, `deleted`). Items have no link. |
| `client.pbx.voicemails.get(subscriber_id, key, *, pbx_host=None)` | `pbx-voicemails:read` | One `Voicemail`, with `content_url` (five minutes). 404 `voicemail_not_found` when the mailbox no longer holds it. `pbx_host` is the server to ask first: the `pbxHost` of a voicemail webhook. |
| `client.pbx.voicemails.transcript(subscriber_id, key, *, pbx_host=None)` | `pbx-voicemails:read` | Our `VoicemailTranscript` of one voicemail: plain `text` (empty when nobody spoke), `language`, `created_at`. 404 `voicemail_transcript_not_found` when `transcript_status` is `none`. |
| `client.pbx.voicemails.save(subscriber_id, key, *, pbx_host=None)` | `pbx-voicemails:write` | Save a `new` voicemail, or restore a `deleted` one. Returns the `Voicemail` as the mailbox shows it after the move (no link). Safe to send again. |
| `client.pbx.voicemails.delete(subscriber_id, key, *, pbx_host=None)` | `pbx-voicemails:write` | Move the voicemail to the trash (`deleted`); `save()` restores it until the phone system removes it one or two nights later. Returns None (204). Safe to send again. |
| `client.pbx.voicemails.download(voicemail)` | — (the link is the authorization) | The `audio/wav` bytes behind a `get()` answer's `content_url`, fetched with no `Authorization` header. A voicemail with no link raises `ValueError` before any request. |
| `client.messages.record(*, from_, to, sender_label, provider_message_id, provider_part_ids, sent_at, body=None, media_urls=(), mark_conversation_read=False)` | `messages:record` | Record a text your own system already sent. Returns an `OutboundMessage`; `replayed` is True on a 200 repeat. |
| `client.inbound_messages.list(*, number=None, from_=None, kind=None, received_after=None, received_before=None, ids=None, after=None, before=None, page_size=None)` | `numbers:read` or `numbers:messaging` | An `InboundMessagePage` of texts sent to your numbers, newest first: iterable, with `next_cursor`. |
| `client.inbound_messages.get(inbound_message_id)` | `numbers:read` or `numbers:messaging` | One `InboundMessage`. A message to a number you do not carry text messaging for is a 404. |
| `client.inbound_messages.download_media(item)` | — (the link is the authorization) | The bytes of one `InboundMessageMediaWithLink`, fetched from its `content_url` with no `Authorization` header. `ValueError` when the item has no link. |
| `client.phone_numbers.set_outbound_caller_name(phone_number_id, *, name)` | `numbers:update` | Set the name that people see when the number calls them (CNAM). Returns None. Safe to send again. |
| `client.phone_numbers.remove_outbound_caller_name(phone_number_id)` | `numbers:update` | Remove that name. None also when the number had none. |
| `webhooks.verify(payload, header, secret, *, tolerance=300)` | — | Raises unless the body is genuine and fresh. |
| `webhooks.parse_message_event(payload)` | — | A `MessageEvent` from a decoded body: a `MessageReceivedEvent`, `MessageSentEvent`, `MessageDeliveredEvent` or `MessageFailedEvent`, one per event type, or an `UnknownMessageEvent` for anything else. `event.test` is True on a test event. Never raises on content. |
| `sender_label(text)` | — | A valid record label made from any text. |
| `is_retryable(error)` | — | Whether the API's contract allows the same call again. |

`AppPage`, `AppPageValue`,
`CallRecord`, `CallRecordPage`, `Customer`, `CustomerPage`, `Fax`,
`FaxAccount`, `FaxAccountNumber`, `FaxAccountPage`, `FaxAccountUser`,
`FaxAccountUserPage`, `FaxDocument`, `FaxPage`, `InboundMessage`,
`InboundMessageMediaItem`, `InboundMessageMediaWithLink`,
`InboundMessagePage`, `MediaLink`,
`MessageDeliveredEvent`, `MessageFailedEvent`, `MessageFailedEventData`,
`MessageReceivedEvent`, `MessageReceivedEventData`, `MessageSender`,
`MessageSentEvent`, `OutboundMessage`, `OutboundMessageEventData`,
`OutboundMessageMediaItem`, `PbxCall`,
`PbxDevice`, `PbxDevicePage`, `PbxSubscriber`, `PbxSubscriberPage`, `Recording`,
`Transcript`, `TranscriptChannel`, `TranscriptSegment`, `UnknownMessageEvent`,
`Voicemail`, `VoicemailList`, `WebhookDelivery`, `WebhookDeliveryPage`, `WebhookEndpoint`,
`WebhookEndpointPage`, `WebhookTestDelivery` and `WebhookTestDeliveryPage`
are frozen dataclasses, and each keeps the JSON
it was built from in `.raw` — so a field the API adds after this release
reaches you without a new SDK.

`NOT_GIVEN` is the sentinel the `create()` and `update()` calls on
`fax_accounts` and `webhook_endpoints` default every optional argument to.
You never need to pass it; it exists so that `None` can mean "clear this
field" on `fax_accounts`, rather than "I said nothing".

### Reaching an endpoint this client does not wrap

The table above is the fax, customer, webhook, phone-system, message-record,
received-message and outbound-caller-name surfaces.
For anything else the API offers, use `client.request()` — the same escape
hatch in both clients, awaited on the async one:

```python
response = client.request("GET", "/v1/sip-trunks")
trunks = response.json()["data"]
```

It carries your credential, your timeout, your User-Agent and the same
typed errors, and it hands back the `httpx.Response` untouched: past that
line the JSON is the API's own, not one of the frozen objects above.

`spec/openapi.yaml` in this repository is the reference for what those
endpoints take and answer. The same shapes are generated into
`ringivo._generated_types` as `TypedDict`s, which your type checker can
read; that module is private, machine-written, and rewritten wholesale
whenever the spec changes.

## Licence

MIT.

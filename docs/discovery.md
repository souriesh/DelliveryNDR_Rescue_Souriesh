# M1 — Discovery Note

**Project:** Dellivery NDR Rescue. **Updated:** 27 December 2026. Details, decisions and progress are in the [discovery log](discovery-log.md).

## 1. Problem

About 18% of Cash-on-Delivery (COD) shipments fail their first delivery attempt. Each failure creates a Non-Delivery Report (NDR) in the Transport Management System (TMS). Staff then call customers by hand, often too late: the parcel is already on its way back. Each return to origin (RTO) costs the brand about ₹150–200 in freight.

**Dellivery loses parcels it could deliver, because customers are not reached and their problem is not solved in time.**

## 2. Users

- **Customers** whose delivery failed. They want a new time, a corrected address, online payment, or to refuse the order.
- **NDR operations team**, 40 people in Gurugram. They contact customers and handle difficult cases.
- **Brand and operations managers.** They want fewer returns, lower cost, and a clear view of results.

## 3. Today's Process

1. The courier cannot deliver, and the TMS records an NDR.
2. The team works through NDRs in spreadsheets and calls customers. It reaches about 35% of them.
3. The team solves the problem, or the parcel goes back.

In the 2,000 supplied NDRs, customers were not reachable (38%), had an address issue (23%), asked for a later day (14%), refused (13%) or had no cash ready (12%). Half are already second attempts, and 31% have no known language.

## 4. Success Metrics

| Metric | Today | Target |
|---|---:|---:|
| RTO rate | 31% | Below 24% |
| Reattempt success rate | Not known | Above 70% |
| Median time to resolve | Not known | Below 2 hours |
| Customers contacted within 30 minutes | Not known | Every eligible customer |
| Cost per rescued shipment | Not known | Above ₹10 needs an explanation |

A booking is not a rescue. Only a delivery confirmed by the TMS counts. The sandbox has shown no "delivered" status so far, so rescues, reattempt success and the RTO rate stay "not known yet".

## 5. Scope

**In scope**

- Collect NDRs from the TMS by polling, with webhooks as an early signal.
- Chat in English, Hindi, Hinglish and Tamil, starting from the reason the delivery failed.
- New slot, corrected address with a pincode check, online payment, or return.
- One reminder, then handover to staff. STOP ends all messages.
- Safe updates to the TMS, and a timeline for each shipment.
- A console with live chats, human takeover and metrics.

**Not in scope**

- Replacing the TMS, the courier or the operations team.
- Sending the chat link by SMS or WhatsApp. The pilot uses web chat.
- Staff login and roles. The pilot must hold sandbox data only.
- Refunds, discounts or free delivery. The assistant never promises them.

## 6. Main Constraints

- The TMS allows 30 requests a minute, is sometimes slow, and failed about 1 in 10 reads in our tests.
- The TMS accepts a second booking, even after a return. Our system must prevent double bookings.
- An address change or online payment does not book a delivery. A slot must be booked too.
- Reattempts are possible from today to 3 days ahead, never on Sundays.
- Phone numbers and addresses must not reach the AI provider or the logs.

## 7. Risks

| Risk | What we do about it |
|---|---|
| Lost webhooks or missed NDRs | Repeated scans of the whole feed |
| Double bookings | One booking per NDR, and the same idempotency key for every retry |
| TMS failures | Retries with growing waits, then handover to staff |
| The AI misunderstands a customer | Fixed rules decide, and nothing is booked without a clear yes |
| Customer data reaches the AI provider | Text is filtered first. An unusually written address could still pass |
| Voice recordings cannot be filtered | Demo only, with a warning before every recording |
| Messages after STOP | The number is blocked at once, before the TMS is told |
| The console is public and has no login | Sandbox data only. Must be decided again before real use |
| Test results look too good | The AI instructions were improved on the same cases. Expect lower scores with real customers |

## 8. Main Open Questions

- Which TMS status means "delivered", and which means "paid"?
- Which channel will send the chat link to customers?
- When does each delivery slot end? We assume 12:00, 16:00 and 20:00 IST.
- How long may customer messages be kept?

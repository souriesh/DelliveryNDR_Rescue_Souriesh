// Words for the codes the backend uses. An unknown code is shown as it is.

export const REASONS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Customer not reachable",
  ADDRESS_ISSUE: "Address issue",
  FUTURE_DELIVERY_REQUESTED: "Asked for later delivery",
  CUSTOMER_REFUSED: "Customer refused",
  COD_NOT_READY: "Cash not ready",
};

export const RESOLUTIONS: Record<string, string> = {
  reschedule: "New delivery slot",
  correct_address: "Corrected address",
  pay_online: "Pay online",
  return_to_origin: "Return to origin",
};

export const OPERATIONS: Record<string, string> = {
  address: "Update address",
  payment_mode: "Create payment link",
  reattempt: "Book delivery",
  rto: "Mark for return",
  opt_out: "Register opt-out",
};

/** Why a request was refused, or why a case went to operations. */
const CODES: Record<string, string> = {
  invalid_request: "Something is missing or not valid. Check each field.",
  slot_passed: "That slot is already over for today.",
  date_in_past: "That date has passed.",
  date_too_far: "Deliveries can be booked up to 3 days ahead.",
  no_sunday_delivery: "There are no deliveries on Sundays.",
  pincode_not_valid: "That pincode does not exist.",
  pincode_not_serviceable: "The courier does not deliver to that pincode.",
  pincode_check_unavailable: "The TMS could not check the pincode. Nothing was saved, so try again.",
  newer_ndr_exists: "This shipment has a newer failed attempt. Open that NDR instead.",
  not_cash_on_delivery: "This order is already prepaid.",
  opted_out: "The customer opted out.",
  operations: "This case is already with operations.",
  unknown_ndr: "No stored NDR has this ID.",
  change_requested: "The customer asked for something different after their first choice.",
  already_handled: "A choice was already recorded for this NDR, so there is no chat.",
  no_reply: "The customer did not reply, even after a reminder.",
  asked_for_person: "The customer asked to talk to a person.",
  abusive: "The customer was abusive, so the chat was ended politely.",
  not_understood: "The bot could not understand the customer after three tries.",
  address_and_payment: "The customer wants to correct the address and pay online. One case can only hold one of these.",
  stopped_before_saved: "The customer agreed to a choice and then said STOP, but the choice could not be saved.",
  shipment_not_open: "The shipment was already booked, returned or closed in the TMS.",
};

export function explain(code: string): string {
  return CODES[code] ?? `The TMS refused it (${code}).`;
}

/** "2026-12-24" as "Thu 24 Dec". A calendar date, so no time zone applies. */
export function day(value: string): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "UTC",
    weekday: "short",
    day: "numeric",
    month: "short",
  }).format(new Date(`${value}T00:00:00Z`));
}

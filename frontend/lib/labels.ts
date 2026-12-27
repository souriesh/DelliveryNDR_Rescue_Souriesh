// Words for the codes the backend uses. An unknown code is shown as it is.

export const REASONS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Customer not reachable",
  ADDRESS_ISSUE: "Address issue",
  FUTURE_DELIVERY_REQUESTED: "Asked for later delivery",
  CUSTOMER_REFUSED: "Customer refused",
  COD_NOT_READY: "Cash not ready",
};

export const LANGUAGES: Record<string, string> = { en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil" };

export const TONES: Record<string, string> = { standard: "Standard", friendly: "Friendly", formal: "Formal" };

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
  left_for_team: "A colleague had this chat and left it for the team.",
  asked_for_person: "The customer asked to talk to a person.",
  abusive: "The customer was abusive, so the chat was ended politely.",
  name_needed: "Enter your name first, so that colleagues see who has the chat.",
  not_owner: "You do not have this chat any more, so nothing was sent.",
  not_taken_over: "Nobody has this chat.",
  owned_by_other: "Someone else has this chat now.",
  take_over_first: "This customer has a chat. Take it over first, so that the assistant does not answer as well.",
  needs_a_person: "The assistant cannot finish this case. Return it to the queue instead.",
  unknown_chat: "There is no chat for this NDR.",
  tms_unavailable: "The TMS is not answering. Try again in a minute.",
  not_understood: "The bot could not understand the customer after three tries.",
  address_and_payment: "The customer wants to correct the address and pay online. One case can only hold one of these.",
  not_allowed_for_brand: "The customer wants something that the assistant may not do for this brand. Please decide.",
  brand_changed: "Someone else changed this brand after you opened it. Close the form and open it again to see their change.",
  unknown_brand: "We have no failed delivery for this brand.",
  landmark_required: "A new address needs a landmark.",
  payment_problem: "The customer says they paid, cannot pay with the link, or wants to pay cash. Check the payment before you answer.",
  unclear_stop: "The customer may want us to stop messaging them, but did not answer clearly.",
  stopped_before_saved: "The customer agreed to a choice and then said STOP, but the choice could not be saved.",
  shipment_not_open: "The shipment was already booked, returned or closed in the TMS.",
};

export function explain(code: string): string {
  return CODES[code] ?? `The TMS refused it (${code}).`;
}

export const INTENTS: Record<string, string> = {
  choose_slot: "Wants a new slot",
  fix_address: "Wants to correct the address",
  pay_online: "Wants to pay online",
  no_longer_wants: "No longer wants the order",
  did_not_order: "Says they did not order",
  discount_or_refund: "Asks for money off",
  wants_human: "Wants a person",
  change_language: "Asks for another language",
  stop_messages: "Said STOP",
  question: "Asks a question",
  small_talk: "Small talk",
  abusive: "Abusive",
  off_topic: "Off topic",
  unclear: "Not understood",
  yes: "Yes",
  no: "No",
};

/** One line of the timeline. */
export function describe({ event, detail }: { event: string; detail: Record<string, string> }): string {
  const operation = OPERATIONS[detail.operation] ?? detail.operation;
  switch (event) {
    case "delivery_failed":
      return `Delivery attempt ${detail.attempt} failed: ${REASONS[detail.reason] ?? detail.reason}`;
    case "ndr_received":
      return "NDR received from the TMS";
    case "chat_opened":
      return "First message sent";
    case "reminder_sent":
      return "Reminder sent";
    case "message":
      return detail.intent ? `Message: ${INTENTS[detail.intent] ?? detail.intent}` : "Message";
    case "tms_requested":
      return `TMS write saved: ${operation}`;
    case "tms_cancelled":
      return `TMS write not sent: ${operation}`;
    case "status_seen":
      return `Status first seen: ${detail.status}`;
    case "resolution_chosen":
      return `Choice recorded: ${RESOLUTIONS[detail.type] ?? detail.type}`;
    case "change_requested":
      return `Asked for a change: ${RESOLUTIONS[detail.type] ?? detail.type}`;
    case "opt_out_requested":
      return "Opt-out recorded";
    case "tms_confirmed":
      return `TMS confirmed: ${operation}${detail.how === "already_in_tms" ? " (was already in place)" : ""}`;
    case "tms_write_failed":
      return `TMS write failed: ${operation} (${detail.code})`;
    case "handed_to_operations":
      return detail.reason ? `Handed to operations: ${explain(detail.reason)}` : "Handed to operations";
    case "resumed":
      return "Customer wrote after the silence, so the assistant answers again";
    case "taken_over":
      return detail.from === "operator" ? "Took the chat from a colleague" : "Took over the chat";
    case "released":
      return detail.to === "assistant" ? "Gave the chat back to the assistant" : "Returned the chat to the queue";
  }
  return event;
}

export function rupees(value: number, digits = 2): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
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

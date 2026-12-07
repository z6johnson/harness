# Classification Guide

The report captures **conference requests and participation interest**, not only bare
requests to register. A person who wants in on the event, on the program, or on the
content has told the working group something it needs to act on. Treat all of those as
retained records, each labelled with a `request_type`.

## Request Types

| `request_type` | What it captures |
|---|---|
| `attendance` | Asks to attend, register, RSVP, or asks what the next steps are. |
| `participation` | Asks to take part, be invited, join the room, or sit on a panel; includes "invite me to participate" and "would you consider including me". |
| `speaker` | Offers or proposes a talk, presentation, demo, or panel slot; includes asking for an exception to a closed or late submission window so a short talk can be submitted. |
| `contributor` | Offers to contribute to programming, content, review, or the event's deliverables without claiming a specific slot. |

One person can have more than one record across the window only if they make separate
asks for different events. For the same person and event, keep the earliest ask and fold
later detail into that record.

## Retain

Retain when the sender:

- asks to attend a named UC AI Conference Series event;
- asks for registration, an invitation, or next steps for attendance;
- asks to participate, present, speak, demo, or join a panel;
- asks for an exception to a submission deadline, a format limit, or an eligibility rule
  so they can propose a session;
- offers to contribute to the event's program, content, or deliverables;
- asks on behalf of a specific person, or asks whether a specific person can attend.

Record the event, request type, requester, affiliation, exact request language, source
message ID, and whether a next step was actually confirmed.

### Retain language seen in practice

These phrasings are requests, even though none of them uses the word "register":

- "I'd like to attend"
- "I'm emailing to express interest in attending"
- "interest in attending"
- "invite me to participate"
- "would you consider an exception so I could submit a short talk"
- "interested in contributing"
- "I'd appreciate the opportunity to attend"
- "please include me" / "please add me" (when the sender is asking for themselves)
- "I would be delighted to attend"
- "would value the chance to attend" / "would appreciate the opportunity to attend"
- "I am writing to express my interest in attending"
- "I am emailing to express my interest in attending"
- "interested in registering"
- "what is needed to be able to attend"
- "let us know if we can be invited" (count the sender, not unnamed colleagues)
- "please invite me to participate"
- "I'd be excited to present"
- "would be interested in contributing"
- "would welcome the opportunity to participate and contribute"

Greetings and closing pleasantries are not the signal; the ask is. Read the whole decoded
body, because these phrasings usually sit in the first or last paragraph of a long note.

## Exclude

| Pattern | Why it is excluded |
|---|---|
| A working group member recommends names for Group A, B, or C | It is invitation-list advice, not a request from the named people. |
| Staff forward or promote the CFP with no personal ask | It is outreach about proposals, not interest from the sender. |
| Staff discuss venue, catering, AV, run of show, or meeting times | It is event operations. |
| A person accepts membership on a working group | It is governance, not conference participation. |
| A leader says they will encourage someone to submit | It is a proposed follow-up about a third party, not a request from that person. |
| A newsletter, hackathon, town hall, or external webinar is advertised | It is outside the five-event series. |
| A named person is added to an invite list by a colleague | The person has not asked; log the recommendation, not a request. |

## Ambiguous Cases

Use the asker's intent and the event named in the request. A message saying "I would like
to join" is retained when the conference context is unambiguous. A message saying "please
add this person to the invitation list" is not retained unless that person also asks.

- **CFP interest from an outside researcher.** If they are describing what they want to
  submit or asking whether they can submit, retain as `speaker` or `contributor`. If they
  only acknowledge the CFP was received, exclude.
- **Working group member offering to help program the event.** Retain as `contributor`
  only when they are offering their own time or content. A planning-team role, a charter
  edit, or a scheduling task stays excluded.
- **A speaker request that arrives after the deadline.** Retain as `speaker` and note the
  deadline problem in the record; do not silently drop it because the window closed.

## Status

A retained request stays `open` until a registration confirmation, invitation, accepted
slot, or completed next-step response is found. A promise to follow up is not
confirmation. Use `referred` when the request was routed elsewhere, and `declined` when a
definitive no was sent.

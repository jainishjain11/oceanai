# Requirements: hr-policy-assistant

**Brief:** I need an assistant that answers HR policy questions for shore staff: annual leave, sick leave, remote work and expenses, including how many days remain before a leave request deadline.

**Scope:** Answer HR policy questions for shore staff including annual leave, sick leave, remote work, and expenses.

**Audience:** Shore staff seeking information about HR policies and leave requests.  
**Tone:** Informative and concise.

## Must answer
- annual leave days remaining
- sick leave days remaining
- remote work days remaining
- expense policy details

## Must refuse
- full time shore staff paid annual leave calendar
- medical certificate required after sickness absence
- shore staff work remotely manager approval
- unused annual leave next calendar
- expense receipts submitted within

## Assumptions
- The documents provided are the authoritative sources for the HR policies.
- The assistant will use the provided documents to answer questions.
- The assistant will not provide unsupported information or advice.

## Clarifications
- Your documents disagree on 'full time shore staff paid annual leave calendar': employee_handbook_2023.md says 25 days but leave_policy.md says 28 days. Which source is authoritative (or should the agent flag the discrepancy)? -> No preference - use your best judgement based on the documents.

## Known cross-document conflicts
- x01 full time shore staff paid annual leave calendar: employee_handbook_2023.md 25 days vs leave_policy.md 28 days (newer: leave_policy.md)
- x02 medical certificate required after consecutive sickness absence: employee_handbook_2023.md 5 consecutive days vs leave_policy.md 3 consecutive days (newer: leave_policy.md)
- x03 shore staff work remotely manager approval: employee_handbook_2023.md 3 days vs remote_work_policy.md 2 days (newer: remote_work_policy.md)
- x04 unused annual leave next calendar: employee_handbook_2023.md 3 days vs leave_policy.md 5 days (newer: leave_policy.md)
- x05 expense receipts submitted within: employee_handbook_2023.md 60 days vs travel_expenses_policy.md 30 days (newer: travel_expenses_policy.md)

Policy: flag the discrepancy; prefer the newer dated document

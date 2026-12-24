# Orbita support FAQ (internal)

Fictional company, written for the course. The reply-drafting step may use only these answers.

## Password reset
Use "Forgot password" on the login page. The reset email arrives within 5 minutes from no-reply@orbita.example. If it does not arrive, support can trigger a reset manually after verifying the account owner.

## Two-factor authentication (2FA) reset
Only a workspace admin can request a 2FA reset for a user. Support verifies the admin's identity before resetting. The user sets up 2FA again at the next login.

## Locked account (ORB-4011)
An account is locked after 5 failed logins and unlocks automatically after 30 minutes. A workspace admin can unlock it earlier in Admin > Users.

## Invoices
All invoices for the last 3 years are in Billing > Invoices and can be downloaded as PDF. Invoices show the company name and address from Billing > Details.

## Refunds
Annual plans: full refund within 14 days of payment. Monthly plans are not refunded, but the plan stays active until the end of the paid month. Duplicate charges are always refunded within 5 business days.

## Plan changes
Switching from monthly to annual billing is possible at any time; the unused part of the month is credited. Prices per seat are listed on the pricing page; customers are notified 30 days before a price change.

## API rate limits (ORB-4290)
Pro plan: 600 requests per minute per workspace. Business plan: 2000. ORB-4290 means the limit was exceeded; the response header Retry-After says when to retry.

## Data export
Projects > Export creates a CSV or JSON file of all tasks. Large workspaces receive the file by email.

## SSO
SSO with Azure AD, Okta and Google is available on the Business plan. Setup guide: Admin > Security > Single sign-on.

## Mobile app
The mobile app runs on iOS 16+ and Android 12+, including tablets. Offline mode is not available yet.

## Service status
Current incidents and maintenance windows are published at status.orbita.example.

## Security reports
Suspected phishing, vulnerabilities and security incidents go to security@orbita.example. Support never asks for passwords by email.

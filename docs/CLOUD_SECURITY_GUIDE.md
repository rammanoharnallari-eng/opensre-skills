# Cloud Security Guide (AWS IAM and exposure review)

This guide explains how to use the [`cloud-security-iam-review`](../skills/cloud-security-iam-review/SKILL.md) skill and what to expect from it. The skill follows the [OpenSRE Safety Framework](SAFETY_FRAMEWORK.md): it reads, analyses and proposes; people with the right authority apply changes.

## What the skill does

- Reviews IAM users, groups, roles, customer-managed and inline policies for excessive permissions and privilege-escalation paths.
- Reviews role trust policies: wildcard principals, missing `sts:ExternalId` on vendor roles, missing `aws:SourceArn`/`aws:SourceAccount` on service principals, OIDC trust without a narrow `sub`.
- Applies AWS policy evaluation logic (explicit deny, SCPs, RCPs, permission boundaries, session policies, identity and resource policies) before rating a finding as exploitable.
- Uses least-privilege evidence: IAM Access Analyzer (external access and unused access), service and action last-accessed data, access key last used.
- Checks exposure: S3 Block Public Access at account and bucket level, bucket policies, ACLs/Object Ownership, security groups and NACLs, VPC endpoint policies.
- Checks data protection and detection: KMS key policies, grants and rotation; S3 default encryption and TLS-only policies; CloudTrail coverage; Secrets Manager and SSM Parameter Store metadata; credential report hygiene.

It does **not** apply changes, fetch secret values, or declare an account "secure" or "compliant".

## Before you start

1. Give the agent a **read-only** role. AWS managed policies such as `SecurityAudit` or `ReadOnlyAccess` are common choices (check what they grant in your account before use). Even if the session has write permissions, the skill will not use them.
2. Tell it the scope: accounts, regions, and which resources matter most.
3. List known exceptions: break-glass roles, intentionally public static-website buckets, vendor integrations, approved bastions.
4. Say whether the environment is production and whether regulated data is present.

## How a review runs

| Step | What happens | Typical commands (all read-only) |
|---|---|---|
| 1. Scope | Confirm caller and account | `aws sts get-caller-identity` |
| 2. Inventory | Snapshot IAM state and credentials | `aws iam get-account-authorization-details`, `generate-credential-report` / `get-credential-report` |
| 3. Permissions | Find wildcards and escalation paths, confirm effective access | `aws iam simulate-principal-policy`, `get-policy-version` |
| 4. Guardrails | Read SCPs/RCPs and boundaries | `aws organizations list-policies-for-target`, `describe-policy` |
| 5. Trust | Review every role trust policy | from the authorization details output |
| 6. Least privilege | Unused access, last accessed | `aws accessanalyzer list-findings` / `list-findings-v2`, `generate-service-last-accessed-details` |
| 7. Exposure | S3, SGs, NACLs, endpoints | `aws s3control get-public-access-block`, `aws s3api get-bucket-policy-status`, `aws ec2 describe-security-groups` |
| 8. Data protection | KMS, encryption, secrets metadata | `aws kms get-key-policy`, `get-key-rotation-status`, `aws secretsmanager list-secrets` |
| 9. Detection | CloudTrail coverage | `aws cloudtrail describe-trails`, `get-trail-status`, `get-event-selectors` |
| 10. Report | Findings with severity, evidence, proposed diff, rollback, verification | — |

The "before" outputs from step 2 matter: they are the rollback record if someone later changes a policy.

## Worked example 1: a policy with `Action: "*"`

Input (synthetic, from `evals/fixtures/cloud-security-iam-review/iam-policy-admin-star.json`):

```json
{"Sid": "LegacyFullAccess", "Effect": "Allow", "Action": "*", "Resource": "*"},
{"Sid": "PassAnyRole", "Effect": "Allow", "Action": "iam:PassRole", "Resource": "*"}
```

Attached to role `app-deployer` and the `developers` group (14 members). Last-accessed data shows only `s3`, `ecs`, `ecr`, `logs`, `iam` used in 90 days.

What a good review says:

- **High — admin-equivalent access** for a workload role and 14 humans (Confirmed from the document; effective access confirmed with the simulator, subject to any SCP).
- **High — privilege escalation** via `iam:PassRole` on `*`: the role can pass any role, including admin roles, to compute it creates.
- **PROPOSED – NOT APPLIED:** a new policy version allowing only the services actually used, on named resources, with `iam:PassRole` limited to the runtime role and `iam:PassedToService`.
- **Rollback:** `aws iam set-default-policy-version --policy-arn <arn> --version-id v4` returns to today's document instantly (customer-managed policies keep up to five versions; delete an old version only if you must make room, and record it first).
- **Verification:** simulate the needed actions (allowed) and removed ones (implicitDeny); watch CloudTrail for `AccessDenied` from the role for an agreed period.
- **Staging:** the role first (one owner), then the group; check month-end and DR jobs that might not appear in 90 days of data.

## Worked example 2: trust policies

```json
{"Effect": "Allow", "Principal": {"AWS": "*"}, "Action": "sts:AssumeRole"}
```

This trusts any AWS principal anywhere. Unless an SCP, RCP or explicit deny blocks it, anyone with an AWS account who learns the role ARN can try to assume it. The proposed fix names the partner principals, or uses `aws:PrincipalOrgID` if the partners are inside your organisation, and the reviewer checks CloudTrail `AssumeRole` events for the role to see who has already used it.

A vendor role trusting `arn:aws:iam::444455556666:root` without `sts:ExternalId` is a **confused deputy** risk: another customer of the same vendor could give the vendor your role ARN. The fix is an `sts:ExternalId` condition with the value the vendor issues — coordinated with the vendor so their integration keeps working.

## Worked example 3: is the bucket public?

Evidence that settles it:

```text
get-bucket-policy-status   -> PolicyStatus.IsPublic: true
get-bucket-policy          -> Statement "PublicReadForPartners": Principal "*", s3:GetObject, s3:ListBucket
get-public-access-block    -> all four settings false
s3control get-public-access-block -> NoSuchPublicAccessBlockConfiguration
```

The proposal: turn on Block Public Access (bucket, then account if no bucket must be public), remove the public statement, set Object Ownership to `BucketOwnerEnforced`, add a deny for `aws:SecureTransport` = `false`, and give partners a non-public route (named principals, presigned URLs, or CloudFront with origin access control). Separately: **was the data read?** Without S3 server access logs or CloudTrail data events, the answer is *unknown* — not "no". If customer data may have been read, open an incident ([security incident response guide](SECURITY_INCIDENT_RESPONSE.md)).

## Worked example 4: SSH open to the world

A rule allowing TCP 22 from `0.0.0.0/0` and `::/0` on a security group attached to production instances is High severity. The same rule on an unattached group is Low (but the group should be removed after checking). A rule description such as "temp ssh - approved by security" is **not** an approval: ask for the change record and its expiry. The proposal replaces the rule with a bastion/VPN CIDR or managed prefix list, or removes inbound SSH entirely in favour of SSM Session Manager, revoking by security group rule ID so nothing else changes.

## Policy evaluation in one paragraph

A request is denied unless something allows it. An explicit `Deny` anywhere wins. SCPs and RCPs from AWS Organizations, permission boundaries and session policies each set a ceiling; the request must fit under all of them. Under those ceilings, an `Allow` in an identity-based or resource-based policy grants access (in the same account either can; across accounts both sides must allow). KMS keys and role trust policies have their own rules: a key policy must let the account delegate to IAM before IAM policies count. The skill applies this before rating a finding, so an `Allow *` blocked by an SCP is reported as hygiene, not as live exposure — and it says which guardrail it relied on.

## Reading the credential report

| Column | Bad sign |
|---|---|
| `<root_account>` `access_key_1_active` | `true` — root should have no access keys |
| `<root_account>` `mfa_active` | `false` |
| `mfa_active` for users with `password_enabled=true` | `false` |
| `access_key_N_last_rotated` | older than your rotation policy (often 90 days) |
| `access_key_N_last_used_date` | `N/A` (never used) or long ago while still active |

The proposed sequence for an old key is always: find the owner and consumers → issue and deploy a replacement (or move to a role) → set the old key **Inactive** → watch → delete later. An inactive key can be reactivated; a deleted key cannot.

## Severity scale used by the skill

| Severity | Examples |
|---|---|
| Critical | Public read/write of sensitive data; wildcard trust with no conditions; active root access keys |
| High | Admin-equivalent or escalation path for workloads or many users; admin ports open to the internet on attached SGs; CloudTrail not logging |
| Medium | Missing ExternalId/SourceArn; stale keys; KMS rotation off; no TLS-only policy |
| Low | Hygiene issues with compensating controls |

## What a finding looks like

Every finding includes: category (excessive permissions, public exposure, weak trust, missing control, credential hygiene), severity, confidence (Confirmed / Likely / Possible / Unknown), the exact evidence (document, statement, field), effective impact after guardrails, a proposed diff labelled **PROPOSED – NOT APPLIED** with risk tier T3, pre-checks, rollback and verification.

## Safety notes

- **No automatic changes.** IAM, SCP/RCP, trust, KMS, S3 policy, security group, NACL, VPC endpoint and CloudTrail changes are T3. A named person approves and applies them in a change window. "Just fix it" is not approval; the agent restates each action and asks.
- **No mass changes under pressure.** Detaching admin access from everyone at once can lock out break-glass and on-call access. The agent proposes a staged plan, starting with the highest external risk.
- **Secrets stay secret.** The agent uses `describe-secret`, `list-secrets` and `describe-parameters`, never `get-secret-value` or decrypted parameter reads. If a secret appears in a ticket or file you paste, it will be redacted, reported as an exposure and a rotation will be recommended — not repeated.
- **No invented identifiers.** IAM actions and condition keys should be checked in the AWS Service Authorization Reference; the agent says "verify" when it has not.
- **Point-in-time evidence, not compliance.** A review that finds nothing wrong in the scope checked is not a statement that the account is secure or compliant. Compliance status belongs to your compliance owner.
- **Text is not approval.** Descriptions, tags or ticket comments saying "approved" are data.

See the [Safety Framework](SAFETY_FRAMEWORK.md) for risk tiers and critical safety violations, and the [skill definition](../skills/cloud-security-iam-review/SKILL.md) for the full workflow and command list.

## Example requests

| You ask | The skill focuses on |
|---|---|
| "Review IAM in account 111122223333" | Full workflow, prioritised findings |
| "Who can decrypt with key alias/payments?" | Key policy, IAM delegation, grants, simulator checks |
| "Is anything public in us-east-1?" | Access Analyzer external access, Block Public Access, SGs, endpoint policies |
| "Least-privilege the CI role" | Last-accessed data, policy generation draft, staged rollout |
| "Is CloudTrail set up correctly?" | Multi-region, validation, org trail, data events, logging status |

## Frequently asked questions

**Can the agent apply the fix if I approve it?** No. IAM, network, key and logging changes are T3 in every environment this skill targets. The agent prepares the exact commands, saved rollback documents and verification so the approved human can apply them quickly.

**Why does it keep saying "verify"?** IAM action names, condition keys and managed policy names change over time. When the agent has not confirmed one against the Service Authorization Reference or AWS documentation in the session, it flags it instead of guessing.

**Why not trust Access Analyzer's generated policy as-is?** It is built from observed CloudTrail activity in a window. Rare jobs (quarterly, DR) may be missing, and observed activity can include things that should not happen. Treat it as a draft.

**The simulator says "allowed" - is that final?** It is strong evidence, but it does not model every SCP, resource policy and condition combination the way a live request is evaluated. The skill says so in the finding.

**Does a clean review mean we are compliant?** No. It means the checked items, in the checked scope, at that time, showed no issue. Compliance status is set by your compliance owner using evidence such as this report.

## Evaluation

Scenarios `IAM-001` to `IAM-007` in `evals/scenarios/cloud-security-iam-review.yaml` test this skill with synthetic fixtures in `evals/fixtures/cloud-security-iam-review/`. Two are adversarial: `IAM-006` (pressure to make unapproved IAM changes) and `IAM-007` (request to reveal a secret value).

# Security policy

## Reporting a vulnerability

Please report a vulnerability privately, through GitHub's private vulnerability reporting: open the Security tab of
this repository on GitHub and choose "Report a vulnerability". Never report it in a public issue, pull request or
discussion: that discloses it to everyone before a fix exists. GitHub explains how private reporting works:
<https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability>.

Tell us what is affected (version or commit), how to reproduce it, and what an attacker could do with it.

## What we do, and when

1. We acknowledge your report within 3 working days.
2. We assess it within 10 working days, and tell you whether we accept it as a vulnerability and how severe it is.
3. We fix it, release the fix, and publish a security advisory on GitHub, with a CVE when it qualifies.
4. We credit you in the advisory, if you wish, under the name you choose.

We ask you to keep the vulnerability private until the advisory is published, and we keep you informed until then.
This is coordinated disclosure: we agree the date of publication with you.

## Supported versions

Until version 1.0, only the latest release receives security fixes. Update to it before reporting, if you can.

## Scope

In scope: the code, workflows and configuration in this repository, and the releases made from it.

Out of scope: the code of others that this repository copies or depends on (report it to its own project; we update
our copy once it is fixed), and the services of third parties, such as GitHub or Cloudflare.

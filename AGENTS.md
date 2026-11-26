# AGENTS.md

## 1. Project Overview
- Project: Echoloom Marketplace
- Description: A decentralized marketplace built on Solana.
- Follow the existing architecture and implementation patterns.

## 2. Tech Stack
- Blockchain: Solana
- Smart Contracts: Rust + Anchor
- Frontend: Follow the existing framework and dependencies.
- Testing: Use the existing test framework.

Do not introduce new dependencies without justification.

## 3. Project Architecture
- Inspect the existing directory structure before making changes.
- Keep business logic separate from UI components.
- Follow the current module boundaries.
- Do not reorganize the project unless explicitly requested.

## 4. Coding Standards
- Follow existing naming conventions.
- Write clean, readable, maintainable code.
- Avoid unnecessary abstractions.
- Avoid code duplication.
- Prefer small, focused functions.
- Do not leave unused code or debug statements.

## 5. Solana & Anchor Guidelines
- Follow Anchor best practices.
- Validate all accounts and signers.
- Verify account ownership and authorization.
- Derive PDAs using the correct seeds and program ID.
- Handle account initialization and closure safely.
- Validate all user-controlled instruction arguments.
- Prevent arithmetic overflow and unauthorized access.
- Preserve account compatibility unless explicitly requested.
- Validate all Cross-Program Invocations (CPIs).
- Use appropriate Anchor account constraints.
- Never trust account addresses supplied by the client without on-chain validation.

## 6. Security
- Never expose private keys, seed phrases, or secrets.
- Never trust frontend validation alone.
- Enforce authorization on-chain.
- Never bypass security checks to make tests pass.
- Treat all external input as untrusted.
- Report security-sensitive changes.
- Protect against account substitution and unauthorized account access.
- Verify token mint, token authority, and token account ownership where applicable.
- Never introduce unsafe fund transfers or unchecked payment logic.

## 7. Testing
- Add tests for new functionality.
- Test success and failure scenarios.
- Test unauthorized access and invalid accounts.
- Test edge cases and invalid state transitions.
- Run relevant tests after modifications.
- Never claim a test passed unless it was actually executed.
- Report any tests that could not be executed.
- Never remove or weaken existing tests just to make the test suite pass.

## 8. Development Workflow
1. Inspect relevant files before editing.
2. Understand existing implementation patterns.
3. Identify the minimum required changes.
4. Implement changes without unrelated refactoring.
5. Run relevant tests and checks.
6. Review the final diff.
7. Summarize modifications and test results.

## 9. Git Safety
- Never run destructive Git commands without approval.
- Never overwrite existing user changes.
- Never reset, clean, or rewrite Git history without approval.
- Do not commit or push unless explicitly requested.

## 10. Documentation
- Update documentation when behavior changes.
- Document new environment variables.
- Keep setup instructions accurate.
- Document breaking changes.
- Keep README instructions consistent with the actual implementation.

## 11. Agent Communication
- Explain important implementation decisions.
- State assumptions explicitly.
- Report limitations and unresolved issues.
- Ask before making irreversible or destructive changes.
- Explain which files were modified and why.
- Report the exact commands executed and their results.

## 12. Official Documentation & References

Use the following official documentation as the primary technical reference.

Do not rely on outdated tutorials, deprecated APIs, or undocumented assumptions when official documentation is available.

### Solana Documentation
- Solana Developer Documentation:
  https://solana.com/docs

- Solana Core Concepts:
  https://solana.com/docs/core

- Solana Accounts:
  https://solana.com/docs/core/accounts

- Solana Programs:
  https://solana.com/docs/core/programs

- Program Derived Addresses (PDAs):
  https://solana.com/docs/core/pda

- Cross-Program Invocations (CPIs):
  https://solana.com/docs/core/cpi

- Solana Security:
  https://solana.com/docs/tools/security

- Solana Cookbook:
  https://solana.com/developers/cookbook

### Anchor Documentation
- Anchor Official Documentation:
  https://www.anchor-lang.com/docs

- Anchor Quickstart:
  https://www.anchor-lang.com/docs/quickstart

- Anchor Account Constraints:
  https://www.anchor-lang.com/docs/references/account-constraints

- Anchor PDA Guide:
  https://www.anchor-lang.com/docs/basics/pda

- Anchor Testing:
  https://www.anchor-lang.com/docs/testing

- Anchor TypeScript Client:
  https://www.anchor-lang.com/docs/clients/typescript

- Anchor CLI Reference:
  https://www.anchor-lang.com/docs/references/cli

### Rust Documentation
- The Rust Programming Language:
  https://doc.rust-lang.org/book/

- Rust Standard Library:
  https://doc.rust-lang.org/std/

- The Cargo Book:
  https://doc.rust-lang.org/cargo/

- Rust Testing:
  https://doc.rust-lang.org/book/ch11-00-testing.html

### Testing & Development
- Anchor Testing Frameworks:
  https://www.anchor-lang.com/docs/testing

- LiteSVM:
  https://www.anchor-lang.com/docs/testing/litesvm

- Solana Local Development:
  https://www.anchor-lang.com/docs/quickstart/local

### Documentation Usage Rules
- Always prefer official documentation over third-party tutorials.
- Check API compatibility with the versions installed in this project.
- Do not blindly copy examples from documentation without checking version compatibility.
- Verify whether an API is deprecated before using it.
- When implementing security-sensitive functionality, consult the relevant Solana and Anchor security documentation.
- When changing account structures, PDA seeds, constraints, or CPIs, review the relevant documentation first.
- If documentation conflicts with the existing implementation, investigate the reason before making changes.
- Do not upgrade dependencies simply because newer documentation demonstrates a newer version.
- Keep implementations consistent with the project's existing dependency versions and architecture.

## 13. Marketplace Business Logic
- Understand existing marketplace workflows before modifying them.
- Preserve the intended transaction lifecycle.
- Validate all state transitions.
- Ensure only authorized users can perform restricted actions.
- Verify payment amounts and recipients.
- Prevent double execution of transactions.
- Preserve escrow and fund custody invariants where applicable.
- Never change marketplace economic rules without explicit approval.

## 14. On-chain / Off-chain Boundaries
- Keep security-critical validation on-chain.
- Never rely exclusively on frontend checks for authorization or payments.
- Keep blockchain state authoritative.
- Use the frontend for presentation, user interaction, and transaction construction.
- Do not duplicate critical business rules in ways that can cause inconsistent behavior.

## 15. Final Verification Checklist
Before considering any task complete:

- [ ] Existing architecture has been preserved.
- [ ] No unrelated files have been modified.
- [ ] No secrets or private keys have been exposed.
- [ ] On-chain authorization and account validation are correct.
- [ ] Relevant tests have been added or updated.
- [ ] Relevant tests have been executed.
- [ ] Build and lint checks have been executed where applicable.
- [ ] No existing functionality has been unintentionally broken.
- [ ] Final changes have been reviewed.
- [ ] Results and known limitations have been reported.
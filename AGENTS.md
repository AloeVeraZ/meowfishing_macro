# meowfishing_macro contributor guidance

Use saved window samples for detection checks. Test scaled windows and a no-match case without sending live input. Verify stop behavior and settings persistence. Keep installer builds separate from publishing.

## Working agreement

- Check the branch and local diff first. Start with the relevant source and nearby tests. Preserve unrelated edits.
- Define the expected result and run the smallest check that demonstrates it. For a documentation change, verify paths and links. Expand testing when shared behavior changes.
- Report what changed, the check and its result, and any unverified behavior. For unfinished work, leave the next step and the revision tested. Keep secrets and private handoffs out of version control.

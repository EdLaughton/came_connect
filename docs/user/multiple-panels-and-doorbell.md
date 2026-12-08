# Experimental multi-panel and doorbell support

This development branch builds on the direct-SIP workaround by samothb74, and the earlier CAME Connect and BPT work by sdeagh and gtapps.

## Multiple doors

First complete manual direct SIP setup as described in [PLX WiFi setup](plx-wifi-setup.md). Open Options → Multiple BPT entrance panels. Enter one line for each entrance that you are authorised to control, in the format:

    Label | target SIP user | panel L3 address

Use only values associated with your own authorised entrances in the authenticated web metadata. Metadata visibility alone is not permission. Do not configure or test other entrances. Clear the field to restore single-door behaviour. Multiple-panel mode intentionally does not expose AUX controls because their panel association has not been validated.

## Incoming rings (experimental)

Reserve a separate unused Mobile App SIP slot for the listener; do not share with a phone or the unlock buttons. In Options → Experimental BPT doorbell listener enter the dedicated SIP username, its password and a verified SHA-256 server certificate fingerprint (64 hexadecimal characters). Clear all three fields to disable.

The listener uses TLS 1.2, pins the peer certificate before sending SIP credentials, renews registration and reconnects with backoff. Obtain and independently verify the pin with the provider; simply trusting a first observed certificate cannot establish server identity. A certificate change requires manual re-verification. For unlock/AUX connections, independently verify and enter the fingerprint under Options → BPT unlock TLS security. If the fingerprint is set, a mismatch fails closed before SIP credentials or commands are sent. Leaving it blank retains the older unverified TLS path.

A native event entity with device class doorbell and event type ring is created. It becomes unavailable when disconnected. Use the Home Assistant Doorbell rang trigger for automations. The listener does not answer calls or send unlock commands. It does not implement full SIP dialog handling or push registration, support audio/video, or guarantee detection of local wired floor calls. Entrance matching uses only unambiguous identity/subject header hints against the explicitly configured panels. If no unique match is found, the event entrance attribute is null. Caller user, panel hint and a short caller signature are available locally for diagnostics; do not publish traces or identifying metadata. Real entrance matching is not yet verified. Test that normal phone and indoor monitor calls continue to work. Avoid automating door unlocking on ring events.

Credentials are stored in the standard HA config entry (not encrypted at rest). Do not publish actual credentials, device identifiers, raw traces, keycodes or certificate pins.

## Validation status

A one-off XTS7 test demonstrated successful registration, accepted door commands for two selected entrances, and receipt of SIP INVITE with a separate account. Concurrent phone ringing was observed in a separate test. These observations do not establish physical unlocking or continuous operation of this branch. Registration renewal, reconnect, coexistence, entrance matching and HA options flow still need real integration testing. Treat this branch as development software, not a supported release.


## Discover entrance panels

Options → Discover BPT entrance panels retrieves candidates from authenticated plant metadata. Select only the entrances assigned to you in CAME Access. No candidates are automatically enabled. This replaces the manual list; the manual options remain available.

## Status entities

With the optional listener configured, the SIP connected binary sensor reflects successful registration and turns off on detected disconnect. The ringing binary sensor turns on with an incoming INVITE and clears on observed CANCEL/BYE, disconnect or a 30-second timeout. It is an estimate, not proof of a call's true duration, and is unavailable while disconnected.

## HACS and testing

The development branch includes hacs.json and an experimental manifest version. It has not been merged to the default branch, released or validated in HACS. Use manual installation for now. Keep a backup before upgrading a working instance. Run the synthetic regression tests from a checkout:

```sh
python -m unittest discover -s tests -p 'test_bpt_multiple_panels.py'
python -m unittest discover -s tests -p 'test_bpt_call_and_discovery.py'
```

These tests do not contact CAME or control doors. Verify each feature on a real authorised installation before releasing.

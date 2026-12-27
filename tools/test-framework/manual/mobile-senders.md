# Manual mobile sender matrix

These checks require a physical sender and must be recorded as manual. A discovered receiver or
an active session alone is not a pass; verify the real image/audio and the requested controls.

## iPhone: AirPlay mirroring

1. Open Control Center and select the target CastBay receiver under Screen Mirroring.
2. Confirm the phone screen appears on the TV and remains responsive for at least 30 seconds.
3. Stop mirroring, confirm the TV leaves the mirror screen, then reconnect once.

Record receiver discovery, first-frame result, stop result, and reconnect result.

## iPhone: AirPlay audio

1. Start a local audio track and select CastBay from the system audio output picker.
2. Confirm audible sound on the TV; test pause/resume, volume, next track, and album art when
   supplied by the source.
3. Stop playback and confirm the receiver returns to its waiting state.

Record which metadata was actually supplied by the sender. Do not infer cover or track-switch
support from a control button alone.

## Xiaomi phone: MiPlay

1. Start a local audio track and choose CastBay from the system media output picker.
2. Confirm audible TV output and real track metadata/cover when supplied.
3. Test pause/resume and next/previous track, then disconnect and reconnect.

MiPlay uses the app's compatible audio listener; there is no separate MiPlay DNS-SD record to
assert. Record sender model/OS and each observed action, without including account or media
content in the shared report.

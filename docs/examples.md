# Dashboard and alerts

These examples use the [built-in Tuya integration](https://www.home-assistant.io/integrations/tuya/). No developer project or custom card is required. Open **Settings → Devices & services → Entities** and replace the example IDs with your own.

## Put the doorbell on a dashboard

Edit the dashboard, add a **Manual** card and paste the YAML. Tap the camera for a larger view. If the live stream fails, check the camera itself before changing the card.

```yaml
type: vertical-stack
cards:
  - type: picture-entity
    entity: camera.front_door
    name: Front door
    camera_view: live
    show_state: false
  - type: entities
    entities:
      - entity: event.front_door_doorbell_picture
        name: Last doorbell picture
```

## Test a notification

Create an empty automation, open **Edit in YAML**, paste the example and save. This produces a notification inside Home Assistant. It sends no image or URL to an external service.

```yaml
alias: Front door picture alert
description: Show one notification when Tuya reports a fresh doorbell picture.
triggers:
  - trigger: state
    entity_id: event.front_door_doorbell_picture
    to: null
conditions:
  - condition: template
    value_template: >-
      {{ trigger.from_state is not none
         and trigger.from_state.state != 'unavailable'
         and trigger.to_state is not none
         and trigger.to_state.attributes.get('event_type') == 'triggered'
         and 0 <= as_timestamp(now()) - as_timestamp(trigger.to_state.state, 0) < 10 }}
actions:
  - action: persistent_notification.create
    data:
      notification_id: front_door_picture
      title: Front door
      message: "Tuya reported a doorbell picture at {{ now().strftime('%H:%M:%S') }}."
mode: restart
```

Press the doorbell to test it. **Run actions** skips the trigger and conditions, so it only checks the notification itself. Repeat the [walk-by test](devices.md) before treating this as a ring alert.

The fixed notification ID updates one notification on each event. The example filters restored and stale timestamps. A newly stamped picture after a reconnect can still pass the filter. Check the actual event type if your model uses a value other than `triggered`.

See Home Assistant’s [event entity](https://www.home-assistant.io/integrations/event/), [state trigger](https://www.home-assistant.io/docs/automation/trigger/#state-trigger) and [persistent notification](https://www.home-assistant.io/integrations/persistent_notification/) guides.

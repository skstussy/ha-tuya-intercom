# Install, update or roll back

If your built-in Tuya doorbell has a **Doorbell picture** event, use linked mode. Keep the original **Tuya** integration, device and camera installed. The separate **Tuya Intercom** integration creates the Ring binary sensor.

If you used the retired repository, back up the old custom component and remove only its **Tuya Intercom** installation before installing from this link. Both repositories use the same integration folder. A cloud entry from 0.1.0 stays in cloud mode until you add a linked entry.

## Marketplace

Home Assistant 2026.11 and later includes [Marketplace](https://www.home-assistant.io/integrations/marketplace/). Its GitHub connection can read public repositories only.

1. Back up Home Assistant. Sign in as an administrator and open **Settings → Marketplace**.
2. Choose **Add from link**. Paste `https://github.com/skstussy/ha-tuya-intercom` and select **Add**. Choose **Integration** if asked.
3. Open **Tuya Intercom**. Check which version or branch is offered, install it and follow the restart prompt.
4. Go to **Settings → Devices & services → Add integration → Tuya Intercom**. Choose the picture event matching your doorbell, for example `event.front_door_doorbell_picture`. Leave the duration at five seconds for the first test.
5. Open **Settings → Devices & services → Entities** and search for **Tuya Intercom Ring**. Check its history after the [press and walk-by test](devices.md). Its attributes show the source and duration. Reload the entry if you rename its source.

If the event list is missing, check that the built-in Tuya picture event exists and is enabled. [Cloud setup](configuration.md) is optional.

Adding a link makes a repository available to your installation. It does not mean the project is listed in the default catalog.

## Older installations with HACS

For a public repository, open **HACS → ⋮ → Custom repositories**. Add the same GitHub URL as an **Integration**, find **Tuya Intercom** and download it. Restart Home Assistant and add the integration from Devices & services. See the [HACS custom repository guide](https://www.hacs.xyz/docs/faq/custom_repositories/).

## Private or manual installation

1. While signed in to GitHub with repository access, choose **Code → Download ZIP** on the branch you intend to test. Extract it locally.
2. Save any existing `tuya_intercom` folder outside `custom_components`. Keep your built-in Tuya configuration.
3. Copy the extracted `custom_components/tuya_intercom` folder into the Home Assistant configuration directory’s `custom_components` folder. Do not copy the outer repository folder.
4. Confirm that `/config/custom_components/tuya_intercom/manifest.json` exists on Home Assistant OS. Restart Home Assistant and add **Tuya Intercom**.

## Upgrade and rollback

For updates from 0.2.0 or later, keep the existing linked entry. Update the integration, restart Home Assistant, then fully refresh each dashboard or reopen the companion app. The integration loads the dashboard module automatically. Test [live view and talk](live-view.md) before relying on incoming calls. The integration requires Home Assistant 2024.7 or later. Dashboard features target Core 2026.12.2 and can vary with frontend versions.

Use one update method at a time. Before switching from a manual copy to Marketplace, preserve your existing folder and check the offered version. Installing an older branch over a newer build may remove features.

To roll back a manual update, remove any entries that require features absent from the older version, restore the entire saved folder and restart Home Assistant. Check that the original Tuya camera and events still appear. For a managed installation, choose the previous version if available or restore your Home Assistant backup.

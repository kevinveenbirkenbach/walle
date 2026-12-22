# Words you will meet

The guides use these words. Keep this page open while you build.


| Word | Meaning |
| --- | --- |
| Control host | Your own Linux computer. You type every command there, never on the Pi. |
| Pi | The Raspberry Pi 5, the box on your desk. |
| Container / instance | A sealed-off box inside the Pi. The agent lives there and cannot reach the rest of the Pi. walle uses [Incus](https://linuxcontainers.org/incus/) for it. |
| LUKS passphrase | The password that unlocks the Pi's encrypted disk after every power-on. |
| SSH | The safe remote connection from your computer to the Pi. |
| Host key | The Pi's fingerprint. It proves you talk to your Pi and not to an impostor. |
| Inventory | The configuration files that describe your Pi and your agent. |
| Vault | Encrypted values inside the inventory. The *vault password* opens them. |
| Deploy | Installing or updating everything on the Pi with one command. |
| Hermes | The AI agent program. |
| LiteLLM | A switchboard that forwards the agent's questions to the AI model. |
| Matrix | An open chat network, like WhatsApp but self-hostable. |

In commands, a word in `CAPITALS` (such as `PI_HOST`) is a setting from your `config.env` file. A word in `<angle brackets>` is a placeholder: replace it, brackets included.

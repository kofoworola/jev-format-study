# Fixtures

Mock action results, saved as `<app>/<ACTION>/<n>.json`. Their structure follows each app's published API specs, and all the values that matter are made up. They were not captured from live systems. [SOURCES.md](SOURCES.md) lists the source of each one.

Each file holds:

| Key | Contents |
|---|---|
| `id`, `action` | The fixture and the action it belongs to |
| `now` | The time at which the action ran |
| `args` | The arguments it ran with |
| `note` | What is notable about the result |
| `based_on` | Whether it starts from the provider's example or only from its schema |
| `response` | The app's own API response |

The fixtures are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), except for the parts taken from a provider's example. Those keep the provider's license, which [THIRD_PARTY.md](../THIRD_PARTY.md) lists.

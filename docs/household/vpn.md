# Put walle behind a VPN

Today every page walle opens sees the internet address of your home. With a VPN he goes out through a tunnel to a company, and pages see the address of that company. If the tunnel breaks, he is offline. He never falls back to your own address.

You type every command on your own computer, in the folder of this repository. You need a plan of a VPN company that offers WireGuard. The files of AirVPN, Mullvad and Proton are understood.

## Step by step

### 1. Install the newest state without a VPN

```bash
make deploy-pi
```

The last line must end with `OK: <PI_HOST> deployed, log ...`. If it says `FAIL`, solve that first. **Do not buy anything yet.**

### 2. Ask whether everything is ready

```bash
make setup-vpn
```

| You see | It means |
| --- | --- |
| `FAIL: FILE is missing; ...` | Good. Everything is ready, only the file is missing. Go on. |
| `FAIL: this version of core would keep walle offline with a VPN ...` | Stop here and buy nothing. Core needs a [small change](../requirements/system/011-vpn.md#what-core-still-needs) first. When it has it, update core and start again at step 1. |
| `FAIL: the firewall on the Pi would keep walle offline with a VPN ...` | Buy nothing. Your computer has the changed core, the Pi has not. Do step 1 again. |
| another `FAIL` | Do what the sentence says and run the command again. |

### 3. Buy the test days

Buy the shortest plan, for example three days at AirVPN. Buy it only now, after steps 1 and 2: **the days start at once**, not with your first connection.

The page of the company then shows until which day your plan runs. Nothing changes at home yet.

### 4. Download one file

Open the page of your VPN company and make a WireGuard file for **one** server. The names on the page can change a little.

| Company | Where |
| --- | --- |
| AirVPN | Client Area, Config Generator: choose Linux, WireGuard and one server, then Generate |
| Mullvad | Account, WireGuard configuration: Linux, generate a key, choose one server, download |
| Proton | Account, Downloads, WireGuard configuration: Linux, choose one server, Create, download |

Your browser now shows one file that ends in `.conf`. If you got a `.zip`, unpack it, take one `.conf` and delete the `.zip`. Both hold the key to your plan, so never send them to anybody.

### 5. Give the file to walle's set-up

```bash
make setup-vpn FILE=~/Downloads/<name of the file>.conf
```

| Step on the screen | What you do |
| --- | --- |
| `Step 1 of 4: read the file` | Nothing. You should see `OK: a WireGuard file for one server ...`. |
| `Step 2 of 4: the devices at home` | Read the list. It shows every device in your home walle may still reach. Type `no` if it is complete, or `yes` to stop and [add a device](#add-a-device-at-home). |
| `Step 3 of 4: write the inventory` | Nothing. You should see `OK: ... every key encrypted, and the VPN is switched on`. |
| `Step 4 of 4: the downloaded file` | Type `yes` to destroy it. Nothing needs it any more, and you can download a new one at any time. |

### 6. Install it

```bash
make deploy-pi
```

The last line must end with `OK: <PI_HOST> deployed, log ...` again. If the deploy stops at `holds no fresh handshake with the provider`, the company did not answer: check that your plan is active, then do steps 4 to 6 with a new file.

### 7. Prove it

```bash
make vpn-check
```

It says how long walle will be offline and asks `Start now?`. Type `yes`. After one to three minutes you should see:

```text
  #  Question                                            Answer
  1  The internet sees another address than your flat's  yes
  2  Name lookups go through the tunnel                  yes
  3  Tunnel stopped: nothing gets out                    yes
  4  His web page answers and his chat works             yes
  5  The Pi answered over SSH the whole time             yes

OK: walle goes out through the VPN, or not at all
```

Does one line say `no`? See [If a line says no](#if-a-line-says-no). A `note:` below line 4 only tells that walle has no chat app yet, so his web page alone was asked.

### 8. Keep it or go back

Happy with it? Buy a longer plan of the same company before the test days end. As a rule the key stays valid, so there is nothing to install. `make vpn-check` tells you. You want another company or another server? Repeat steps 4 to 7 with the new file.

To go back:

```bash
make vpn-off
make deploy-pi
```

The first command answers `OK: ...enabled is false in ...`, the second one ends with `OK: <PI_HOST> deployed, log ...` as before.

After that walle uses the address of your home again. `make vpn-on` and `make deploy-pi` bring the VPN back. When you are done with a company for good, also delete the key or the device on its page.

## What the tunnel hides, and what it does not

| Who | Sees |
| --- | --- |
| Pages walle opens | the address of the VPN company, not yours |
| Your internet company | that you use a VPN and how much, not which pages |
| The VPN company | which servers walle talks to and when. You move your trust to it, so choose one you trust. |
| Pages where walle signs in, his AI provider, his Matrix server | who he is, as before. A login says more than an address. |
| Devices at home on the list | walle, as before |

- Only walle's box is in the tunnel. The Pi itself, your phone and your computer are not.
- `make vpn-check` never shows an address, but it has to ask others. `api.ipify.org` sees the address of your home and the one of the VPN shortly after each other, so it could connect the two. The name servers `1.1.1.1`, `8.8.8.8` and `9.9.9.9` get a few test questions about random names under `example.com`.
- Some pages turn visitors with a VPN away or ask them to solve a puzzle. That is no fault of your set-up.
- Names that only your router knows, such as `nas.fritz.box`, no longer work for walle. Give him the number of the device instead.

## Add a device at home

Two firewalls lie on the way, and each one has its own list. You write the device down once, and the commands copy it.

1. Add the device to `network.lan_egress` in `access.yml`, with its own reason. If the line ends with `[]`, delete the `[]` first.

   ```yaml
   lan_egress:
     - {cidr: <number of the device>/32, proto: tcp, port: <port>, reason: "<why>"}
   ```

2. Run `make render`. Copy the `lan_egress` line from `inventory/live/vars/<PI_HOST>.yml` over the same line in `inventory/live/host_vars/<PI_HOST>.yml`.
3. Do step 5 of this page. The VPN runs already and the file is gone? Download a new one first; your plan stays the same.
4. `make check-inventory` must show no `BLOCK`, and no `WARN` about `lan_egress`. Then run `make deploy-pi`.

## If a line says no

Below every `no` stands `why:`. Look for its text here. If it asks you to run the check again, do that first.

| Line | `why:` | What to do |
| --- | --- | --- |
| 1 | `the provider does not answer ...` | Your plan has ended, or the server is gone. Do steps 4 to 7 with a new file. walle stays offline until then. |
| 1 | `the tunnel is not running` | Run `make deploy-pi`. If it stops with an error, read the log it names. |
| 1 | `the box shows the address of your flat` or `... over IPv6 ...` | The tunnel does not lie around the box. Run `make check-inventory`, solve every `BLOCK`, then run `make deploy-pi`. |
| 1 | `the tunnel is up, but the box gets nothing through it` | Core's firewall blocks the way. Update core, then run `make deploy-pi`. |
| 1 | `the Pi could not ask the internet ...` | Your internet at home is down, or `api.ipify.org` is. Try again later. |
| 1 | `the box does not run` | Start it with `make deploy-instance`, then check again. |
| 2 | `a lookup left past the tunnel` | Others can see which pages walle opens. Run `make deploy-pi`, then check again. |
| 2 | another text | Solve line 1 first. If line 1 says yes, check again. |
| 3 | `this got out: ...` | walle can get out without the tunnel. Run `make deploy-pi`, then check again. If it still says no, treat the VPN as not working. |
| 3 | another text | The check could not measure. Wait a minute, then check again. |
| 4 | `not connected: ...` | Lines 1 and 2 say yes? Then his chat server is at home and missing on the list: [add it](#add-a-device-at-home). |
| 4 | `his web page does not answer` or `the agent does not run` | This has nothing to do with the VPN. Run `make status`. |
| 5 | `... logins failed` | Your computer lost the Pi for a moment. Check cable and Wi-Fi, then check again. |
| any | `the Pi did not answer` | The reason stands further up on the screen, after `FAIL` or `ERROR`. |

walle is offline for a long time although your plan is active? The company may have moved the server to another address. `make deploy-pi` looks it up again.

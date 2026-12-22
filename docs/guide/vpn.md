# Put walle behind a VPN

Today every page walle opens sees the internet address of your home. With a VPN he goes out through a tunnel to a company, and pages see the address of that company. If the tunnel breaks, he is offline. He never falls back to your own address.

You type every command on your own computer, in the folder of this repository. You need a plan of a VPN company that offers WireGuard. The files of AirVPN, Mullvad and Proton are understood.

## Step by step

### 1. Install the newest state without a VPN

```bash
make deploy-pi
```

The last line must be `OK: <PI_HOST> deployed, log ...`. If it says `FAIL`, solve that first. **Do not buy anything yet.**

### 2. Ask whether everything is ready

```bash
make setup-vpn
```

| You see | It means |
| --- | --- |
| `FAIL: FILE is missing; ...` | Good. Everything is ready, only the file is missing. Go on. |
| `FAIL: this version of core would keep walle offline with a VPN ...` | Stop here. Update core first, then start again at step 1. |
| another `FAIL` | Do what the sentence says and run the command again. |

### 3. Buy the test days

Buy the shortest plan, for example three days at AirVPN. Buy it only now, after steps 1 and 2: **the days start at once**, not with your first connection.

### 4. Download one file

Open the page of your VPN company and make a WireGuard file for **one** server. The names on the page can change a little.

| Company | Where |
| --- | --- |
| AirVPN | Client Area, Config Generator: choose Linux, WireGuard and one server, then Generate |
| Mullvad | Account, WireGuard configuration: Linux, generate a key, choose one server, download |
| Proton | Account, Downloads, WireGuard configuration: Linux, choose one server, Create, download |

Your browser now shows one file that ends in `.conf`. If you got a `.zip`, unpack it and take one `.conf`. The file holds the key to your plan, so never send it to anybody.

### 5. Give the file to walle's set-up

```bash
make setup-vpn FILE=~/Downloads/<name of the file>.conf
```

| Step on the screen | What you do |
| --- | --- |
| `Step 1 of 4: read the file` | Nothing. You should see `OK: a WireGuard file for one server ...`. |
| `Step 2 of 4: the devices at home` | Read the list. It shows every device in your home walle may still reach. Type `no` if it is complete, or `yes` to stop and [add a device](#add-a-device-at-home). |
| `Step 3 of 4: write the inventory` | Nothing. You should see `OK: ... both keys encrypted, and the VPN is switched on`. |
| `Step 4 of 4: the downloaded file` | Type `yes` to destroy it. Nothing needs it any more, and you can download a new one at any time. |

### 6. Install it

```bash
make deploy-pi
```

The last line must be `OK: <PI_HOST> deployed, log ...` again. If the deploy stops at `holds no fresh handshake with the provider`, the company did not answer: check that your plan is active, then do steps 4 to 6 with a new file.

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

Does one line say `no`? See [If a line says no](#if-a-line-says-no).

### 8. Keep it or go back

Happy with it? Buy a longer plan of the same company before the test days end. As a rule the key stays valid, so there is nothing to install. `make vpn-check` tells you. You want another company or another server? Repeat steps 4 to 7 with the new file.

To go back:

```bash
make vpn-off
make deploy-pi
```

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
- `make vpn-check` asks the page `api.ipify.org` for both addresses, so that page sees them once. It never shows them.
- Some pages turn visitors with a VPN away or ask them to solve a puzzle. That is no fault of your set-up.
- Names that only your router knows, such as `nas.fritz.box`, no longer work for walle. Give him the number of the device instead.

## Add a device at home

Two lists must name the device, one for each firewall on the way.

1. Add it to `network.lan_egress` in `access.yml`, with its own reason:

   ```yaml
   - {cidr: <number of the device>/32, proto: tcp, port: <port>, reason: <why>}
   ```

2. Run `make render`. Copy the `lan_egress` line from `inventory/live/vars/<PI_HOST>.yml` to the same place in `inventory/live/host_vars/<PI_HOST>.yml`.
3. The VPN is already set up? Then also add the device in that file under `svc-net-wireguard`, `networks`, `provider`, `lan_egress`:

   ```yaml
   - address: <number of the device>
     port: <port>
     protocol: tcp
   ```

   Otherwise run step 5 again. It copies the list for you.
4. `make check-inventory` must show no `BLOCK` and no `WARN` about `lan_egress`. Then run `make deploy-pi`.

## If a line says no

| Line | What to do |
| --- | --- |
| 1, `the provider does not answer` | Your plan has ended, or the server is gone. Download a new file and do steps 5 to 7. walle stays offline until then. |
| 1, `the box shows the address of your flat` | The tunnel does not cover the box. Run `make deploy-pi`. Still no? Run `make check-inventory` and read the log of the deploy. |
| 1, `the tunnel is up, but the box gets nothing through it` | Core's firewall blocks the way. Update core, run `make deploy-pi`. |
| 2 | Lookups tell others which pages walle opens. Run `make deploy-pi`, then check again. |
| 3 | walle can get out without the tunnel. Run `make deploy-pi`, then check again. If it still says no, treat the VPN as not working. |
| 4 | Lines 1 and 2 say yes? Then his chat server is at home and missing on the list: [add it](#add-a-device-at-home). |
| 5 | Your computer lost the Pi for a moment. Check cable and Wi-Fi, then check again. |

walle is offline for a long time although your plan is active? The company may have moved the server to another address. `make deploy-pi` looks it up again.

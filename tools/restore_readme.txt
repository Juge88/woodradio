THIS IS THE RADIO'S BACKUP, MADE @DATE@

Keep it to yourself. It has the radio's Spotify and weather keys in it.

If the radio's memory card dies, this turns a new card into the radio again.
It takes about half an hour, and most of that is waiting.
If you'd rather have company, open a chat with Claude and say
"the radio's memory card died and I have the backup".


WHAT YOU NEED

  - A new microSD card, 16 GB or bigger
  - The PC, and something to plug the card into it
  - This backup file, copied to the PC. Leave it as it is, don't unpack it.


1. WRITE THE NEW CARD

  Get "Raspberry Pi Imager" from raspberrypi.com/software and open it.

    Device:   Raspberry Pi 3
    System:   Raspberry Pi OS (other), then Raspberry Pi OS Lite (32-bit)
              The radio ran: @OS@

  When it asks about settings, fill these in:

    Hostname:       @HOST@
    User name:      @USER@
    Password:       any password you'll remember
    Wi-Fi:          your network's name and password
    Time zone:      @TZ@
    SSH:            on, with a password

  Then write the card.


2. PUT THIS FILE ON IT

  Take the card out of the PC and plug it back in. A drive called "bootfs"
  shows up. Copy your newest backup file onto it. If Windows offers to format
  anything, say no. Then eject the card.


3. START THE RADIO WITH IT

  Put the card in the radio, plug the radio in, and wait 5 minutes.
  The screen stays blank or white for now. That's normal.


4. TWO LINES TO PASTE

  On the PC, open Command Prompt and connect to the radio:

    ssh @USER@@@HOST@.local

  (If it says REMOTE HOST IDENTIFICATION HAS CHANGED, that's only because the
  card is new. Run   ssh-keygen -R @HOST@.local   and connect again.)

  Then paste this and press Enter:

    cd ~ && sudo tar xzf "$(ls /boot/firmware/radio-backup* | tail -1)" && sudo bash radio-backup/restore.sh

  It says what it's doing as it goes. At the end it checks everything and
  restarts, and it's the radio again.


GOOD TO KNOW

  - Phones that were paired over Bluetooth need pairing again.
  - If the app says Spotify needs signing in again, do that in the app:
    More, then Spotify sign-in.
  - Updates since this backup install themselves overnight.

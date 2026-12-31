PGA TOUR RESTORATION PATCH
Restores single-player career mode in PGA TOUR 2K21 (PC) after the servers shut down.

A fan-made project. Not affiliated with or endorsed by 2K, HB Studios or the PGA TOUR.
It contains no game files. You need your own installed copy of the game.


WHAT YOU GET
------------
- Career mode: menus, courses, rounds, saving and resuming mid-round, standings,
  new seasons, sponsors, rivals, levels, money, purchases and statistics
- A 150-tier Club Pass with items, coins (VC) and XP boosts, all free
- Rival rewards, including for rivals your career save already shows as beaten


WHAT YOU NEED
-------------
- Windows 10 or 11 (64-bit)
- PGA TOUR 2K21 installed through Steam, final version (build 515844)
- A Windows account that can approve administrator requests (needed for setup)
- About 200 MB of free space, plus room for backups

You do NOT need to install Python or anything else. It is included.


FIRST-TIME SETUP
----------------
1. Start the game once from Steam, wait for the main menu, then quit.
   Leave Steam running and signed in.

2. Keep this program folder somewhere ordinary, such as Documents, not in
   Program Files or in the game's folder.

3. Double-click "PGA Tour Restoration Patch.bat".
   If Windows shows "Windows protected your PC", click More info > Run anyway.

4. At the menu, press Enter (Play).

5. The program finds your game and patches it. When Windows asks for permission,
   click Yes. This is for the hosts file (explained below) and normally only
   happens the first time.

   If the game is not found automatically, you are asked for its folder:
   in Steam, right-click the game > Manage > Browse local files, then copy the
   address from the top of that window and paste it into the program.

6. On the first run it copies course information out of your game. This can take
   a few minutes. Wait for it.

7. When it says READY, the game starts. Go to career mode.


EVERY TIME YOU PLAY
-------------------
1. Double-click "PGA Tour Restoration Patch.bat" and press Enter.
2. Play.
3. Quit the game first, THEN close the program window.

The window must stay open the whole time you play. It is standing in for 2K's
server. If you start the game without it, career mode will not work.


CLUB PASS
---------
- 500 XP per tier, 150 tiers, everything on the free track.
- Items get rarer as you go: bronze, silver, gold, purple, then pink.
- Tiers you have already reached are awarded when you open the Club Pass.
- To switch the pass off, rename app\clubpass.json.


RIVAL REWARDS
-------------
Automatic. Rivals your career save shows as beaten have their items unlocked when
the game starts. Nothing to do.


RESULTS FROM EVENTS YOU FINISHED BEFORE INSTALLING (optional)
-------------------------------------------------------------
If you already had a career, the results of events you finished earlier may be
missing from the standings. This rebuilds them from totals you type in.

1. With the patch running, finish at least one event.
2. Quit the game and close the program window.
3. Start the program, choose 2, and enter your totals for the earlier events.

The split between individual events is an estimate, and round scores are copied
from a later event. You can run it again to change the numbers.


YOUR DATA AND BACKUPS
---------------------
Career save (made by the game):
  %USERPROFILE%\AppData\LocalLow\2K\PGA TOUR 2K21\Tour
Everything this program records (event results, purchases, unlocks, replays):
  userdata\server_data    <-- do not delete

Each time you press Play, both are copied into userdata\save_backups. The newest
20 of each are kept.

To go back to a backup:
1. Quit the game, close the program, and turn off Steam Cloud for the game
   (Steam > right-click the game > Properties > General).
2. Copy a backup .tour file into the Tour folder. Remove the date and time from
   the front of its name so it matches the original name, and replace that file.
3. Rename userdata\server_data to server_data_old. Copy the backup folder ending
   in "-server_data" with the closest date and time into userdata and rename it
   to server_data.
4. Start the program and the game, check your career, then turn Steam Cloud on.


MOVING TO A NEW VERSION, OR FROM AN EARLIER TEST VERSION
--------------------------------------------------------
New version: copy your userdata folder into the new program folder.

Earlier test version of this fix (loose scripts in one folder): copy its
"server_data" and "found_courses" folders into this program's userdata folder
BEFORE the first run. Create the userdata folder if it is not there. Then stop
using the old scripts.


WHAT IS CHANGED ON YOUR COMPUTER
--------------------------------
1. golf_Data\GameAssembly.dll in the game folder is patched so the game accepts
   the program's local certificate. The original is kept next to it as
   GameAssembly.dll.original.
   Note: while patched, the game does not check the identity of any server it
   connects to. Undo the patch if you stop using this.
2. One line is added to the Windows hosts file, pointing the old server name
   (tgc4pc.hb-studios.com) at your own computer:
     127.0.0.1 tgc4pc.hb-studios.com # PGA Tour Restoration Patch
3. The program listens on port 443, only for connections from your own computer,
   and only while its window is open.


UNDOING / UNINSTALLING
----------------------
Quit the game, start the program, choose 3 and type YES. Then delete the program
folder if you like. Your career save is not touched. Keep the userdata folder if
you might come back.


TROUBLESHOOTING
---------------
"Port 443 is already in use"
  Close other copies of this program. If it still happens, open Command Prompt,
  run   netstat -ano | findstr :443
  and look for a LISTENING line on 127.0.0.1:443 or 0.0.0.0:443. The last number
  is the process ID; find it in Task Manager > Details. Web server software and
  virtual machine tools are common causes. Close that program and try again.

"This copy of GameAssembly.dll is not the version this patch was made for"
  Nothing was changed. In Steam: right-click the game > Properties > Installed
  Files > Verify integrity of game files. Then try again. If it still says this,
  your copy is a different version and is not supported.

Hosts file
  If the entry "did not stick", your antivirus is probably protecting the hosts
  file. Allow the change in its settings, or open Notepad as administrator, open
  C:\Windows\System32\drivers\etc\hosts and add the line shown above yourself.

Antivirus warns about or removes files
  Programs that patch a game and edit the hosts file can be flagged. Everything
  in the "app" folder is plain readable text, so you can check what it does.

Career mode does not load
  Check the program window is open and says "Server running". Quit the game and
  start it again. After Steam verifies or repairs the game, the patch is removed;
  pressing Play puts it back.

Courses are missing
  Delete the userdata\found_courses folder and press Play again.

Reporting a problem
  Useful files: userdata\requests.log, userdata\error.log, and Player.log from
  %USERPROFILE%\AppData\LocalLow\2K\PGA TOUR 2K21
  These contain your Steam ID and career details. Check them before posting.


KNOWN LIMITS
------------
- The game fixes were tested on one PC with an existing career. Starting a
  brand-new career on a fresh install has NOT been tested yet. Back up your
  career save before first use.
- The replay camera in menus is buggy.
- Some amounts are estimates because 2K's real values are unknown: the event
  money bonus, Club Pass coin rewards and the XP boost size.
- Some statistics (such as rough, bunker and missed fairway) are not rebuilt.
- Online features, community features and the golfer portrait are not rebuilt.
- Not every level-up unlock has been checked.


SHARING
-------
Share the original zip file. Never share your userdata folder.

Included software: Python (python\LICENSE.txt), UnityPy and its libraries
(licence details in python\Lib\site-packages).

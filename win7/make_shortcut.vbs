' RRXP communicator - create a shortcut (used by install_win7.bat; works on Windows 7 without PowerShell 3)
' cscript //nologo make_shortcut.vbs "<link.lnk>" "<target.exe>" "<working dir>" "<description>"
Set a = WScript.Arguments
If a.Count < 3 Then WScript.Quit 1
Set ws = CreateObject("WScript.Shell")
Set s = ws.CreateShortcut(a(0))
s.TargetPath = a(1)
s.WorkingDirectory = a(2)
s.IconLocation = a(1) & ",0"
If a.Count > 3 Then s.Description = a(3)
s.Save

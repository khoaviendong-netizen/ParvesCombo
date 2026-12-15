import re, subprocess, sys, time, xml.etree.ElementTree as ET
from pathlib import Path
def adb(*args, timeout=30):
    return subprocess.check_output(["adb",*args],text=True,timeout=timeout,stderr=subprocess.STDOUT).strip()
def shell(*args): return adb("shell",*args,timeout=120)
device=None
def setup_accessibility():
    import os, tempfile, venv
    try:
        import uiautomator2 as ui
    except ImportError:
        folder=Path(tempfile.gettempdir())/"notebook-test-python"
        if not Path(folder,"bin","python").exists():
            venv.create(folder,with_pip=True)
        py=str(Path(folder,"bin","python"))
        subprocess.run([py,"-m","pip","-q","install","uiautomator2==3.4.0"],check=True)
        os.execv(py,[py,*sys.argv])
    return ui.connect()
def tree():
    for _ in range(4):
        try: return ET.fromstring(device.dump_hierarchy(compressed=False,pretty=False))
        except (ET.ParseError, RuntimeError): time.sleep(.5)
    raise AssertionError("Android accessibility tree unavailable")
def center(n):
    bounds=list(map(int,re.findall(r"-?\d+",n.get("bounds",""))))
    if len(bounds)!=4 or bounds[2]<=bounds[0] or bounds[3]<=bounds[1]:return None
    return (bounds[0]+bounds[2])//2,(bounds[1]+bounds[3])//2
def names(n): return [n.get("text",""),n.get("content-desc",""),n.get("hint","")]
def find(label, partial=False):
    for i in range(6):
        t=tree()
        for n in t.iter("node"):
            if center(n) and any((label in s if partial else label==s) for s in names(n)):
                return n
        time.sleep(.3)
    print("Visible controls:",[(n.get("class"),names(n)) for n in t.iter("node") if any(names(n))][:26])
    raise AssertionError("Missing "+label)
def tap(n):
    x,y=center(n); shell("input","tap",str(x),str(y));time.sleep(.4)
def keyboards():
    state=shell("dumpsys","input_method")
    flag=re.findall(r"\bmInputShown=(true|false)",state)
    if flag:return flag[-1]=="true"
    result=shell("dumpsys","window","insets")
    lines=[l for l in result.splitlines() if "type=ime " in l or "mType=ime " in l]
    if lines:return any("isible=true" in l for l in lines)
    raise AssertionError("Unable to read keyboard visibility")
def wait_ime(want,label):
    for _ in range(18):
        if keyboards()==want: print("PASS",label,flush=True);return
        time.sleep(.2)
    raise AssertionError(label+" expected IME "+str(want))
def edits():
    return [n for n in tree().iter("node") if n.get("class")=="android.widget.EditText" and center(n)]
def navback(): shell("input","keyevent","4");time.sleep(.4)
def app():
    global device
    device=setup_accessibility()
    print("APK install:",adb("install","-r","Personal-Notebook-Plus-1.1.apk"),flush=True)
    shell("wm","dismiss-keyguard")
    shell("settings","put","system","screen_off_timeout","600000")
    shell("settings","put","secure","show_ime_with_hard_keyboard","1")
    started=shell("am","start","-W","-n","bd.personal.notebook.diary/bd.personal.notebook.paper.Notebook")
    print("Activity start:",started,flush=True)
    assert "Error" not in started
    print("Foreground activity:",device.app_current(),flush=True)
    time.sleep(2)
    tap(find("নতুন"))
    tap(find("নতুন নোট",True))
    wait_ime(True,"new notes accept typing")
    fields=edits();assert len(fields)>=2,[(a.get("class"),names(a)) for a in fields]
    tap(fields[0]);shell("input","text","NotebookSwipeTest")
    fields=edits()
    remaining=[n for n in fields if "NotebookSwipeTest" not in names(n)]
    assert remaining,"Note body field"
    tap(remaining[-1]);shell("input","text","KeyboardTest"+("%sScroll" * 125))
    if keyboards():navback()
    tap(find("সেভ"))
    title=find("NotebookSwipeTest",True);tap(title)
    find("পড়ার মোড",True);wait_ime(False,"saved note opens with keyboard closed")
    tap(find("NotebookSwipeTest",True));wait_ime(False,"tap on title")
    width,height=map(int,re.search(r"(\d+)x(\d+)",shell("wm","size")).groups())
    shell("input","tap",str(width//2),str(height//2));wait_ime(False,"tap on body")
    for _ in range(3):
        shell("input","swipe",str(width//2),str(height*3//4),str(width//2),str(height//3),"440")
    wait_ime(False,"three scroll gestures")
    time.sleep(1.2)
    tap(find("নোট সম্পাদনা করুন",True));wait_ime(True,"pencil beside pin opens keyboard")
    shell("input","text","Edited")
    if keyboards():navback()
    tap(find("সেভ"));find("পড়ার মোড",True);wait_ime(False,"save returns to reading")
try:app()
except BaseException:
    print(adb("logcat","-d","-s","AndroidRuntime:E","chromium:E","art:E","ActivityTaskManager:W")[-3500:])
    raise

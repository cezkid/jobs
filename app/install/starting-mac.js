// The sign that a start runs, on a Mac: on screen from the double-click until the side bar is up.
// osascript -l JavaScript starting-mac.js <root folder> [--dry]   (start-mac.sh runs it beside the start)
// Closes when <root>/.data/start-done is as new as this process (app/launch.py START_DONE), after CAP_S, or
// on a click. --dry: builds the window, never shows it, waits 1 s at most, prints what happened as JSON.
ObjC.import('Cocoa');

var CAP_S = 60, DRY_CAP_S = 1, POLL_S = 0.1;
// the bridge hands these constants back as strings or too big => literals
var FLOATING_LEVEL = 3, ACCESSORY_POLICY = 1, BORDERLESS = 0, BACKING_BUFFERED = 2;
var LEFT_MOUSE_DOWN = 1, EVENT_MASK = 0xFFFFFFFF, SPINNER_STYLE = 1;
var WIDTH = 300, HEIGHT = 110;

function mtime(path) {
  var attrs = $.NSFileManager.defaultManager.attributesOfItemAtPathError(path, null);
  if (attrs.isNil()) return null;
  var date = attrs.objectForKey('NSFileModificationDate');
  return date.isNil() ? null : date.timeIntervalSince1970;
}

function run(argv) {
  var dry = argv.indexOf('--dry') !== -1;
  var root = argv.filter(function (a) { return a.slice(0, 2) !== '--'; })[0] || '.';
  // whole seconds: a done file of the same second counts, the last start's never does
  var started = Date.now() / 1000, since = Math.floor(started);

  var app = $.NSApplication.sharedApplication;
  app.setActivationPolicy(ACCESSORY_POLICY);  // no Dock icon
  var win = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer($.NSMakeRect(0, 0, WIDTH, HEIGHT), BORDERLESS, BACKING_BUFFERED, false);
  win.level = FLOATING_LEVEL;  // a VS Code window that opens would cover it before the side bar shows
  win.releasedWhenClosed = false;
  win.hasShadow = true;
  win.center;

  var label = $.NSTextField.labelWithString('Opening CEZ Job Finder...');
  label.sizeToFit;
  label.setFrameOrigin($.NSMakePoint(Math.round((WIDTH - label.frame.size.width) / 2), 62));
  win.contentView.addSubview(label);
  var spinner = $.NSProgressIndicator.alloc.initWithFrame($.NSMakeRect((WIDTH - 20) / 2, 26, 20, 20));
  spinner.style = SPINNER_STYLE;
  spinner.indeterminate = true;
  spinner.startAnimation(null);
  win.contentView.addSubview(spinner);

  app.finishLaunching;
  if (!dry) win.orderFrontRegardless;  // in front w/o taking the keyboard from the app in use
  var cap = dry ? DRY_CAP_S : CAP_S, closed = 'cap';
  while (Date.now() / 1000 - started < cap) {
    var done = mtime(root + '/.data/start-done');
    if (done !== null && done >= since) { closed = 'done'; break; }
    // runUntilDate never delivers clicks; events are read here and dropped
    var event = app.nextEventMatchingMaskUntilDateInModeDequeue(EVENT_MASK,
      $.NSDate.dateWithTimeIntervalSinceNow(POLL_S), $.NSDefaultRunLoopMode, true);
    if (!event.isNil() && Number(event.type) === LEFT_MOUSE_DOWN && Number(event.windowNumber) === Number(win.windowNumber)) {
      closed = 'click';
      break;
    }
  }
  var report = dry ? JSON.stringify({ shown: Boolean(win.visible), closed: closed, cap: CAP_S }) : '';
  win.close;
  return report;
}

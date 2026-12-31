"""Bounded, event-driven repaint of this application's Windows client tree.

Never pumps a nested Tk event loop, polls, changes DWM/driver settings or paints
another process. Layout settles at idle before requesting Tk exposure events.
"""
import sys
import tkinter as tk
import native_surface

def redraw(window):
    if sys.platform!='win32':return
    # Keep painting in Tk's normal event loop instead of forcing synchronous
    # Win32 background erasure. Each visible child receives its full region;
    # the guard deliberately does not listen to Expose, avoiding a paint loop.
    nodes=[window]
    while nodes:
        widget=nodes.pop();nodes.extend(widget.winfo_children())
        if widget.winfo_viewable():
            widget.event_generate('<Expose>',x=0,y=0,width=widget.winfo_width(),height=widget.winfo_height(),count=0)

class Guard:
    def __init__(self,window,painter=redraw):
        self.window=window;self.painter=painter;self.pending=None;self.closed=False
        self.surface()
        window.bind('<Map>',self.mapped,add='+')
        window.bind('<Activate>',self.mapped,add='+')
        window.bind('<<NotebookTabChanged>>',self.changed,add='+')
        window.bind('<Destroy>',self.destroyed,add='+')
        # A child Toplevel has its own toplevel bindtag, not the owner's path.
        # Observe that class explicitly; preserve all existing class callbacks.
        window.bind_class('Toplevel','<Destroy>',self.destroyed,add='+')
        self.request()
    def request(self):
        if not self.closed and self.pending is None:
            self.pending=self.window.after_idle(self.flush)
    def mapped(self,event):
        if event.widget is self.window:self.surface();self.request()
    def surface(self):
        try:native_surface.prepare(self.window)
        except (tk.TclError,OSError) as error:self.window._fluxscope_surface_error=type(error).__name__
    def changed(self,event):self.request()
    def destroyed(self,event):
        if event.widget is self.window:
            self.closed=True
            if self.pending is not None:
                try:self.window.after_cancel(self.pending)
                except tk.TclError:pass
                self.pending=None
        elif isinstance(event.widget,tk.Toplevel):self.request()
    def flush(self):
        self.pending=None
        if self.closed:return
        try:
            if self.window.winfo_exists() and self.window.winfo_viewable():self.painter(self.window)
        except (tk.TclError,OSError) as error:
            # Preserve normal Tk painting if an exposure request fails.
            # Keep a diagnostic for tests/support, never show a false success.
            self.window._fluxscope_paint_error=type(error).__name__

def install(window):
    guard=getattr(window,'_fluxscope_paint_guard',None)
    if guard is None:guard=Guard(window);window._fluxscope_paint_guard=guard
    return guard

def reveal(window,ready=None):
    def show():
        if window.winfo_exists():
            guard=install(window);window.deiconify();guard.request()
            if ready is not None:window.after_idle(ready)
    window.after_idle(show)

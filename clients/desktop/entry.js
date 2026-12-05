if (process.env.DL_DESKTOP_SURFACE === 'console') await import('./console-window.js')
else await import('./main.js')

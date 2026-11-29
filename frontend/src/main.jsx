import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Customer } from './Customer'
import { Ops } from './Ops'
import { Merchant } from './Merchant'
import './styles.css'

function screen() {
  if (location.hash.startsWith('#/customer')) return 'customer'
  if (location.hash.startsWith('#/merchant')) return 'merchant'
  return 'ops'
}

function App() {
  const [view, setView] = useState(screen)
  useEffect(() => {
    const route = () => setView(screen())
    window.addEventListener('hashchange', route)
    return () => window.removeEventListener('hashchange', route)
  }, [])
  return <div className={view === 'customer' ? 'app app-customer' : 'app'}>
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">R</span>Resolve AI</div>
      <nav aria-label="Screen">
        <a className={view === 'ops' ? 'current' : ''} href="#/ops">Operations</a>
        <a className={view === 'customer' ? 'current' : ''} href="#/customer">Customer</a>
        <a className={view === 'merchant' ? 'current' : ''} href="#/merchant">Merchant journeys</a>
      </nav>
      <span className="sim-badge">SIMULATED</span>
    </header>
    {view === 'customer' ? <Customer /> : view === 'merchant' ? <Merchant /> : <Ops />}
    <footer>Simulated environment. Not connected to UPI, NPCI or any bank.</footer>
  </div>
}

createRoot(document.getElementById('root')).render(<App />)

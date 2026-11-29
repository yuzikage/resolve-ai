import React, { useCallback, useEffect, useRef, useState } from 'react'
import { clock, money, request, usePoll } from './api'

function paymentStatus(payment) {
  const merchantStatuses = {
    PROTECTED: 'Temporary credits added',
    DUE: 'Replacement payment due',
    OVERDUE: 'Replacement payment overdue',
    PAID: 'Bill paid',
    DUPLICATE_REVIEW: 'Bill paid · extra payment in review',
    CANCELLED_PENDING: 'Cancelled · checking reversal',
    CANCELLED: 'Cancelled · no payment due',
    DISPUTED: 'Disputed · under review',
  }
  if (payment.merchant_order_status) return merchantStatuses[payment.merchant_order_status] || 'Checking payment'
  if (payment.reversed) return 'Bank reversal received'
  if (payment.outcome === 'AUTO_CREDITED') return 'Temporary credit added'
  if (payment.outcome === 'ESCALATED') return 'With a specialist'
  return 'Checking payment'
}

function PaymentCards({ payments, walletEntries }) {
  return payments.map(payment => <article className="payment-card" key={payment.id}>
    <header><b>{money(payment.amount_inr)}</b><span>{paymentStatus(payment)}</span></header>
    <p>{payment.merchant_id} · {payment.id}</p>
    {payment.case_id && <p>Specialist case #{payment.case_id}</p>}
    {walletEntries.filter(entry => entry.txn_id === payment.id).map(entry => <p key={entry.id}>
      {entry.amount_inr > 0 ? '+' : '−'}{money(Math.abs(entry.amount_inr))}
      {' '}{entry.kind === 'PROVISIONAL_CREDIT' ? 'temporary wallet credit' : 'temporary wallet credit adjusted'}
    </p>)}
  </article>)
}

export function Customer({ embeddedUser, transactionIds = null }) {
  const [selectedUser, setUser] = useState('u1')
  const user = embeddedUser || selectedUser
  const Container = embeddedUser ? 'section' : 'main'
  const [text, setText] = useState('')
  const [feedback, setFeedback] = useState('')
  const [busy, setBusy] = useState(false)
  const [loadingAudio, setLoadingAudio] = useState(null)
  const [audioFeedback, setAudioFeedback] = useState(null)
  const player = useRef(null)
  const read = useCallback(() => request('/customer/' + user), [user])
  const { data, error } = usePoll(read)
  const customer = data?.id === user ? data : null
  const payments = customer?.payments || []
  const notifications = customer?.notifications.filter(note => !transactionIds || transactionIds.includes(note.txn_id)) || []
  const visiblePayments = transactionIds
    ? transactionIds.map(id => payments.find(payment => payment.id === id)).filter(Boolean)
    : payments
  const paymentById = Object.fromEntries(payments.map(payment => [payment.id, payment]))
  useEffect(() => () => {
    player.current?.controller.abort()
    player.current?.audio?.pause()
    if (player.current?.url) URL.revokeObjectURL(player.current.url)
    player.current = null
  }, [user])

  async function listen(note) {
    setAudioFeedback(null)
    const params = new URLSearchParams({ text: note.text, lang: note.language })
    const path = '/api/tts?' + params
    let active = player.current
    if (active?.path !== path || !active.audio) {
      active?.audio?.pause()
      if (active?.url) URL.revokeObjectURL(active.url)
      active = { path, controller: new AbortController() }
      player.current = active
      setLoadingAudio(note.id)
      try {
        const response = await fetch(path, { signal: active.controller.signal })
        if (!response.ok) {
          const error = await response.json().catch(() => ({}))
          throw new Error(error.detail || 'Audio is unavailable for this update.')
        }
        const blob = await response.blob()
        if (player.current !== active) return
        active.url = URL.createObjectURL(blob)
        active.audio = new Audio(active.url)
      } catch (error) {
        if (player.current === active) setAudioFeedback({ id: note.id, text: error.message })
        return
      } finally {
        if (player.current === active) setLoadingAudio(null)
      }
    }
    try {
      active.audio.currentTime = 0
      await active.audio.play()
    } catch (error) {
      if (player.current === active) {
        setAudioFeedback({ id: note.id, text: error.name === 'NotAllowedError'
          ? 'Audio is ready. Click Listen again to play it.'
          : 'This audio could not be played by your browser.' })
      }
    }
  }

  async function action(work) {
    setBusy(true)
    setFeedback('')
    try { await work() } catch (err) { setFeedback(err.message) } finally { setBusy(false) }
  }

  return <Container className={embeddedUser ? 'customer embedded-customer' : 'customer'} aria-label="Customer view">
    <div className="phone">
      {!embeddedUser && <label className="profile">Demo customer
        <select value={user} disabled={busy || loadingAudio !== null} onChange={event => {
          setUser(event.target.value); setText(''); setFeedback(''); setAudioFeedback(null)
        }}>
          <option value="u1">Asha</option><option value="u2">Dhruv</option><option value="u3">Meera</option>
        </select>
      </label>}
      {!embeddedUser && <label className="profile">Update language
        <select value={customer?.language || ''} disabled={busy || !customer} onChange={event => {
          const language = event.target.value
          action(() => request('/customer/' + user + '/language', { language }))
        }}>
          <option value="" disabled>Loading…</option>
          <option value="en">English</option><option value="hi">हिन्दी</option><option value="gu">ગુજરાતી</option>
        </select>
      </label>}
      <section className="wallet">
        {embeddedUser ? <h3>{customer?.name || 'Customer'}’s wallet</h3>
          : <h1>{customer?.name || 'Customer'}’s wallet</h1>}
        <span>App wallet balance</span>
        <strong>{customer ? money(customer.balance) : '…'}</strong>
      </section>
      {customer?.overdue_order && <p className="customer-hold">
        New demo checkouts are paused. <a href={'#/merchant?bill=' + encodeURIComponent(customer.overdue_order)}>Resolve bill {customer.overdue_order}</a>
      </p>}
      <section className="notifications">
        <h2>{embeddedUser ? 'This run’s payments' : 'Simulated payments'}</h2>
        <PaymentCards payments={visiblePayments} walletEntries={customer?.wallet_entries || []} />
        {!visiblePayments.length && <p className="muted">{embeddedUser ? 'Payments appear here when the scenario starts.' : 'No payments for this customer yet.'}</p>}
      </section>
      <section className="notifications">
        <h2>Payment updates</h2>
        {error && <p role="status">{error}</p>}
        {notifications.map(note => <article className="notification" key={note.id}>
          <div><span className="language">{paymentById[note.txn_id] ? money(paymentById[note.txn_id].amount_inr) + ' · ' : ''}
            {note.txn_id} · {note.language.toUpperCase()}</span><time>{clock(note.created_at)}</time></div>
          <p lang={note.language}>{note.text}</p>
          {customer.voice_languages.includes(note.language) &&
            <button className="listen" onClick={() => listen(note)} disabled={loadingAudio !== null}
              aria-label="Play spoken payment update">{loadingAudio === note.id ? 'Loading audio…' : 'Listen'}</button>}
          {audioFeedback?.id === note.id && <p className="chat-feedback" role="status">{audioFeedback.text}</p>}
        </article>)}
        {!notifications.length && !error && <p className="muted">No payment updates yet.</p>}
        {!embeddedUser && <form className="chat" onSubmit={event => {
          event.preventDefault()
          action(async () => {
            await request('/customer/' + user + '/message', { text }); setText('')
          })
        }}>
          <label htmlFor="customer-message">Ask about your latest payment</label>
          <div><input id="customer-message" maxLength={500} value={text} onChange={event => setText(event.target.value)} />
            <button disabled={busy || !text.trim()}>Send</button></div>
        </form>}
        {feedback && <p className="chat-feedback" role="status">{feedback}</p>}
      </section>
    </div>
  </Container>
}

import React, { useCallback, useState } from 'react'
import { clock, label, money, request, usePoll } from './api'

const readScenarios = () => request('/merchant/scenarios')
const statuses = {
  CHECKING: 'Payment being checked',
  PROTECTED: 'Payment being checked',
  DUE: 'Replacement payment due',
  OVERDUE: 'Overdue',
  PAID: 'Bill paid',
  DUPLICATE_REVIEW: 'Bill paid · extra payment in review',
  CANCELLED_PENDING: 'Cancelled · checking bank reversal',
  CANCELLED: 'Cancelled · no payment due',
  DISPUTED: 'Collection paused · under review',
}
const ledgerLabels = {
  ADVANCE: 'Temporary merchant advance',
  PAYMENT: 'Verified payment received',
  ADVANCE_OFFSET: 'Advance settled against payment',
  PROVISIONAL_CREDIT: 'Temporary wallet credit',
  RECONCILE_DEBIT: 'Temporary wallet credit adjusted',
  RECEIVABLE: 'Separate wallet amount to review',
}

function Entries({ entries }) {
  return <ul className="merchant-entries">{entries.map(entry => <li key={entry.id}>
    <span>{ledgerLabels[entry.kind]}</span>
    <b>{entry.amount_inr < 0 ? '−' : entry.kind === 'RECEIVABLE' ? '' : '+'}{money(Math.abs(entry.amount_inr))}</b>
  </li>)}</ul>
}

function CustomerSide({ order, act, busy }) {
  const { customer, notifications } = order
  const canPay = order.actions.some(action => action.id === 'replacement_paid')
  const canDispute = canPay && order.actions.some(action => action.id === 'dispute')
  return <section className="panel merchant-customer" aria-label="Customer view">
    <div className="panel-heading"><h3>{customer.name} · Customer</h3><span className="chip">{customer.language.toUpperCase()}</span></div>
    <div className="merchant-balance"><span>App wallet balance</span><strong>{money(customer.wallet_balance)}</strong></div>
    <p className={customer.checkout_paused ? 'merchant-hold' : 'merchant-access'}>
      {customer.checkout_paused ? 'New checkouts paused' : 'New checkouts available'}
    </p>
    <Entries entries={customer.wallet_entries} />
    {canPay && <div className="merchant-actions">
      <button className="start-scenario" disabled={busy} onClick={() => act('replacement_paid')}>Approve {money(order.amount_inr)} payment</button>
      {canDispute && <button className="reset" disabled={busy} onClick={() => act('dispute')}>Get help</button>}
    </div>}
    <h4>Payment updates</h4>
    <ol className="merchant-notes">{notifications.map(note => <li key={note.id}>
      <time>{clock(note.created_at)}</time>
      <p lang={note.language}>{note.text}</p>
    </li>)}</ol>
  </section>
}

function MerchantSide({ order }) {
  const hasAdvance = order.merchant_entries.some(entry => entry.kind === 'ADVANCE')
  return <section className="panel" aria-label="Merchant view">
    <div className="panel-heading"><h3>{order.merchant} · Merchant</h3></div>
    <div className="merchant-balance"><span>Simulated settlement for this bill</span><strong>{money(order.settlement_balance)}</strong></div>
    {hasAdvance && <p className="merchant-access">{order.advance_outstanding
      ? money(order.advance_outstanding) + ' advance outstanding'
      : 'Merchant advance settled'}</p>}
    <Entries entries={order.merchant_entries} />
    {order.receipts.length > 0 && <ul className="merchant-receipts">{order.receipts.map(receipt => <li key={receipt.reference}>
      <span>{receipt.kind === 'DUPLICATE' ? 'Extra payment under review' : label(receipt.kind) + ' payment'} · {money(receipt.amount_inr)}</span>
      <code>{receipt.reference}</code>
    </li>)}</ul>}
    {order.case && <article className="merchant-case">
      <h4>Specialist case #{order.case.id}</h4>
      <p>{order.case.summary}</p>
      {order.case.evidence.fulfillment === 'DISPUTED' && <p>Collection is paused while the specialist checks whether the bill is due.</p>}
    </article>}
  </section>
}

export function Merchant() {
  const { data: scenarios, error } = usePoll(readScenarios)
  const [linkedOrder, setLinkedOrder] = useState(() => new URLSearchParams(location.hash.split('?')[1]).get('bill'))
  const [selected, setSelected] = useState(() => linkedOrder?.split('-')[0] || 'M1')
  const [snapshot, setSnapshot] = useState(null)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const scenario = scenarios?.find(item => item.id === selected)
  const orderId = snapshot?.txn_id || linkedOrder || scenario?.latest_order
  const readOrder = useCallback(async () => orderId ? request('/merchant/orders/' + orderId) : null, [orderId])
  const { data: loaded } = usePoll(readOrder)
  const polled = loaded?.txn_id === orderId ? loaded : null
  const order = snapshot && (!polled || snapshot.timeline.at(-1)?.id > polled.timeline.at(-1)?.id) ? snapshot : polled

  async function run(work) {
    setBusy(true)
    setFeedback('')
    try { setSnapshot(await work()) } catch (err) { setFeedback(err.message) } finally { setBusy(false) }
  }

  function act(action) {
    run(() => request('/merchant/orders/' + order.txn_id + '/' + action, {}))
  }

  return <main className="ops merchant-demo">
    <div className="screen-heading"><h1>Merchant journeys</h1></div>
    {(feedback || error) && <p className="feedback" role="status">{feedback || error}</p>}
    <div className="merchant-layout">
      <aside className="panel controls">
        <div className="panel-heading"><h2>Scenarios</h2></div>
        {scenarios?.map(item => <button className="scenario" key={item.id} disabled={busy}
          aria-pressed={selected === item.id} onClick={() => {
            setSelected(item.id); setLinkedOrder(null); setSnapshot(null); setFeedback('')
          }}>
          <small>{item.id}</small><span><b>{item.label}</b><span>{item.customer}</span></span>
        </button>)}
        <button className="reset" disabled={busy || !scenarios} onClick={() => run(async () => {
          await request('/sim/reset', {})
          setLinkedOrder(null)
          return null
        })}>Reset all simulations</button>
      </aside>

      {scenario && <div className="merchant-workspace">
        <section className="panel checkout">
          <p className="checkout-meta">{scenario.customer} · {scenario.merchant} · {money(scenario.amount_inr)}</p>
          <h2>{scenario.label}</h2>
          <p>{scenario.story}</p>
          <p className="muted">{scenario.focus}</p>
          <button className="start-scenario" disabled={busy} onClick={() => run(() => request('/merchant/scenarios/' + selected + '/run', {}))}>
            {order ? 'Start another bill' : 'Start ' + selected}
          </button>
        </section>

        {order && <>
          <section className="panel merchant-status" aria-label="Bill status">
            <div><span>{order.txn_id} · {money(order.amount_inr)}</span><h2>{statuses[order.status]}</h2></div>
            <dl>
              <div><dt>Original bank payment</dt><dd>{order.bank_status === 'DEBIT_CONFIRMED' ? 'Debit confirmed' : label(order.bank_status)}</dd></div>
              <div><dt>Merchant bill</dt><dd>{label(order.merchant_status)}</dd></div>
              <div><dt>Order fulfillment</dt><dd>{label(order.fulfillment)}</dd></div>
            </dl>
            {order.status === 'DUE' && <p className="muted">{order.grace_hours}-hour repayment window in the simulation.</p>}
            <div className="merchant-actions">
              {order.actions.filter(action => action.id !== 'replacement_paid' &&
                (action.id !== 'dispute' || order.status === 'CHECKING')).map(action =>
                <button className="reset" key={action.id} disabled={busy} onClick={() => act(action.id)}>{action.label}</button>)}
            </div>
          </section>
          <div className="merchant-sides">
            <CustomerSide order={order} act={act} busy={busy} />
            <MerchantSide order={order} />
          </div>
          <section className="panel" aria-label="What happened">
            <div className="panel-heading"><h3>What happened</h3></div>
            <ol className="journey-steps">{order.timeline.map(event => <li key={event.id}>
              <div><b>{event.detail.title}</b><p>{event.detail.description}</p></div>
              <time>{clock(event.created_at)}</time>
            </li>)}</ol>
          </section>
        </>}
      </div>}
    </div>
  </main>
}

import React from 'react';

export function CheckoutPanel({
  cart,
  stage,
  latestOrder,
  orders,
  onUpdateQuantity,
  onRemoveItem,
  onPlaceOrder,
  onTrackOrder,
}) {
  const items = cart?.items || [];

  return (
    <section aria-labelledby="checkout-heading" className="card">
      <h2 id="checkout-heading">Shopping Cart &amp; Order Management</h2>
      <p>
        <strong>Stage:</strong> {stage || 'browsing'} | <strong>Items:</strong> {cart?.item_count || 0} |{' '}
        <strong>Subtotal:</strong> ₹{cart?.subtotal || 0} | <strong>Total:</strong> ₹{cart?.total || 0}
      </p>

      {items.length === 0 ? (
        <p className="muted">Your cart is empty. Add a product by voice or button.</p>
      ) : (
        <ul className="cart-list">
          {items.map((item) => (
            <li key={item.product.id} className="cart-item">
              <div>
                <strong>{item.product.name}</strong> — ₹{item.product.price} x {item.quantity} ={' '}
                <strong>₹{item.line_total}</strong>
              </div>
              <div className="cart-item-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  aria-label={`Decrease quantity of ${item.product.name}`}
                  onClick={() => onUpdateQuantity(item.product.id, item.quantity - 1)}
                >
                  -
                </button>
                <span aria-live="polite">{item.quantity}</span>
                <button
                  type="button"
                  className="btn-secondary"
                  aria-label={`Increase quantity of ${item.product.name}`}
                  onClick={() => onUpdateQuantity(item.product.id, item.quantity + 1)}
                >
                  +
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => onRemoveItem(item.product.id)}
                >
                  Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {items.length > 0 && (
        <div className="voice-actions">
          <button type="button" className="btn-primary" onClick={onPlaceOrder}>
            Confirm &amp; Place Order (₹{cart?.total || 0})
          </button>
        </div>
      )}

      {latestOrder && (
        <div className="order-confirmation" role="status" aria-live="polite">
          <h3>Order Confirmation</h3>
          <p>
            <strong>Order ID:</strong> {latestOrder.order_id} | <strong>Status:</strong>{' '}
            <span className="status-badge">{latestOrder.status}</span> | <strong>Total:</strong> ₹
            {latestOrder.total}
          </p>
          <p className="muted">
            Deliver to: {latestOrder.customer_name} ({latestOrder.phone}), {latestOrder.delivery_address}
          </p>
        </div>
      )}

      <div className="orders-history">
        <div className="orders-header">
          <h3>Order History ({orders?.length || 0})</h3>
          <button type="button" className="btn-secondary" onClick={onTrackOrder}>
            Track Latest Order (Voice)
          </button>
        </div>
        {orders && orders.length > 0 ? (
          <ul className="cart-list">
            {orders.map((ord) => (
              <li key={ord.order_id} className="cart-item">
                <span>
                  <strong>{ord.order_id}</strong> — ₹{ord.total} ({ord.items.length} item(s))
                </span>
                <span className="status-badge">{ord.status}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No orders placed yet.</p>
        )}
      </div>
    </section>
  );
}

import React from 'react';

export function DeliveryForm({
  deliveryInfo,
  onDeliveryFieldChange,
  consentToSave,
  onConsentChange,
  onSaveProfile,
}) {
  const fields = [
    { key: 'full_name', label: 'Full Name', placeholder: 'e.g. Babu Kumar' },
    { key: 'mobile', label: 'Phone Number', placeholder: '10-digit mobile' },
    { key: 'address', label: 'Delivery Address', placeholder: 'Street / Door No.' },
    { key: 'city', label: 'City', placeholder: 'e.g. Chennai' },
    { key: 'state', label: 'State', placeholder: 'e.g. Tamil Nadu' },
    { key: 'pin_code', label: 'PIN Code', placeholder: '6-digit PIN' },
  ];

  return (
    <section aria-labelledby="delivery-heading" className="card">
      <h2 id="delivery-heading">Delivery Information (Voice or Keyboard)</h2>
      <div className="controls-grid">
        {fields.map(({ key, label, placeholder }) => (
          <div key={key} className="control-group">
            <label htmlFor={`delivery-${key}`}>{label}</label>
            <input
              id={`delivery-${key}`}
              type="text"
              value={deliveryInfo?.[key] || ''}
              placeholder={placeholder}
              onChange={(e) => onDeliveryFieldChange(key, e.target.value)}
            />
          </div>
        ))}
      </div>

      <div className="delivery-actions">
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={consentToSave}
            onChange={(e) => onConsentChange(e.target.checked)}
          />
          Securely save my encrypted delivery details for future orders
        </label>

        <button
          type="button"
          className="btn-secondary"
          onClick={onSaveProfile}
          disabled={!consentToSave}
        >
          Save Delivery Profile
        </button>
      </div>
    </section>
  );
}

const params = new URLSearchParams(location.search);
const ORDER = {
  order_id: params.get('order') || '',
};

function getToken() {
  return params.get('token') || localStorage.getItem('access_token') || '';
}

async function getStripe() {
  const res = await fetch('/api/payments/config');
  const data = await res.json();
  if (!res.ok || !data.stripe_publishable_key) {
    alert('Stripe publishable key is not configured');
    throw new Error('missing stripe publishable key');
  }
  return Stripe(data.stripe_publishable_key);
}

async function createPayment(extra) {
  const token = getToken();
  const headers = {'Content-Type': 'application/json'};
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch('/api/payments', {
    method: 'POST',
    headers,
    body: JSON.stringify({...ORDER, ...extra}),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(JSON.stringify(data.detail));
    throw new Error('create payment failed');
  }
  return data;
}

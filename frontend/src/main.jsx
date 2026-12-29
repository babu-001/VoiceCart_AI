import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import AdminApp from './AdminApp';
import CommonLogin from './CommonLogin';
import './App.css';

const path = window.location.pathname;
const RootApp =
  path === '/shop'
    ? App
    : path === '/admin/dashboard'
      ? AdminApp
      : CommonLogin;

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <RootApp />
  </React.StrictMode>
);

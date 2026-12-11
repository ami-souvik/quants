import React from "react";

interface IconProps {
  size?: number;
  className?: string;
}

export function ShopifyBagIcon({ size = 20 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M19.5 6.2L17.6 5.8C17.4 4.1 16.1 2.8 14.3 2.8C13.9 2.8 13.5 2.9 13.1 3.1C12.7 2.4 12 2 11.2 2C9.4 2 8.2 3.5 8 5.6L5.5 6.4C4.9 6.6 4.5 7.1 4.4 7.7L3 19.6C2.9 20.4 3.5 21.1 4.3 21.2L15.8 22.8C16.6 22.9 17.3 22.4 17.4 21.6L20.5 7.4C20.6 6.8 20.1 6.3 19.5 6.2Z"
        fill="#95BF47"
      />
      <path
        d="M15.8 22.8L20.5 7.4C20.6 6.8 20.1 6.3 19.5 6.2L17.6 5.8L15.8 22.8Z"
        fill="#5E8E3E"
      />
      <path
        d="M11.6 10.6C11.1 10.4 10.5 10.3 10 10.4C9.2 10.6 8.9 11.2 9.1 11.7C9.3 12.2 10.2 12.5 10.9 12.9C11.9 13.4 12.3 14.2 12.1 15.2C11.9 16.5 10.6 17.2 9.1 17C8.2 16.9 7.5 16.5 7 16L7.6 14.8C8.1 15.2 8.7 15.5 9.3 15.6C9.9 15.7 10.4 15.4 10.5 14.9C10.6 14.4 10.2 14.1 9.4 13.7C8.4 13.2 7.6 12.5 7.7 11.4C7.9 10.2 9 9.3 10.4 9.2C11.2 9.1 11.8 9.3 12.3 9.5L11.6 10.6Z"
        fill="#ffffff"
      />
    </svg>
  );
}

export function SidekickBadgeIcon({ size = 20 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="10" fill="#4B28B5" />
      <circle cx="12" cy="12.5" r="5.5" fill="#ffffff" />
      <circle cx="10.2" cy="12" r="1.1" fill="#101010" />
      <circle cx="13.8" cy="12" r="1.1" fill="#101010" />
      <path d="M9.8 14.2C10.4 14.9 11.2 15.2 12 15.2C12.8 15.2 13.6 14.9 14.2 14.2" stroke="#101010" strokeWidth="1.2" strokeLinecap="round" />
    </svg>
  );
}

export function HomeIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3 9.2L10 3.5L17 9.2V16.5C17 17.05 16.55 17.5 16 17.5H4C3.45 17.5 3 17.05 3 16.5V9.2Z" />
      <path d="M7.5 17.5V11.5H12.5V17.5" />
    </svg>
  );
}

export function OrdersIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3.5 6.5L5.5 3.5H14.5L16.5 6.5V15.5C16.5 16.05 16.05 16.5 15.5 16.5H4.5C3.95 16.5 3.5 16.05 3.5 15.5V6.5Z" />
      <path d="M3.5 7H7.2C7.5 8.2 8.6 9 10 9C11.4 9 12.5 8.2 12.8 7H16.5" />
    </svg>
  );
}

export function ProductsIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M10.8 3.2L16.8 9.2C17.2 9.6 17.2 10.2 16.8 10.6L10.6 16.8C10.2 17.2 9.6 17.2 9.2 16.8L3.2 10.8V4.2C3.2 3.65 3.65 3.2 4.2 3.2H10.8Z" />
      <circle cx="6.8" cy="6.8" r="1" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function CustomersIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="10" cy="6.5" r="3" />
      <path d="M4 16.5C4 13.7 6.7 11.5 10 11.5C13.3 11.5 16 13.7 16 16.5" />
    </svg>
  );
}

export function GrowthIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3.5 13.5C3.5 9.6 6.4 6.5 10 6.5C13.6 6.5 16.5 9.6 16.5 13.5" />
      <path d="M10 12.5L13 8.5" />
    </svg>
  );
}

export function DiscountsIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="10" cy="10" r="7" />
      <path d="M7.5 12.5L12.5 7.5" />
      <circle cx="7.5" cy="7.5" r="0.8" fill="currentColor" stroke="none" />
      <circle cx="12.5" cy="12.5" r="0.8" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function ContentIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="14" height="12" rx="2" />
      <path d="M6.5 13L9 10L11.5 12.5L13.5 10.5L16.5 13.5" />
    </svg>
  );
}

export function MarketsIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="10" cy="10" r="7" />
      <path d="M3.5 10H16.5M10 3C12 5 12.8 7.5 12.8 10C12.8 12.5 12 15 10 17C8 15 7.2 12.5 7.2 10C7.2 7.5 8 5 10 3Z" />
    </svg>
  );
}

export function AnalyticsIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4.5 16V11M10 16V4M15.5 16V8" />
    </svg>
  );
}

export function StoreIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3.5 8L4.8 4H15.2L16.5 8" />
      <path d="M4.5 8.5V16H15.5V8.5" />
      <path d="M8 16V12H12V16" />
    </svg>
  );
}

export function SettingsIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="10" cy="10" r="2.8" />
      <path d="M10 3V4.8M10 15.2V17M3 10H4.8M15.2 10H17M5 5L6.3 6.3M13.7 13.7L15 15M15 5L13.7 6.3M6.3 13.7L5 15" />
    </svg>
  );
}

export function SearchIcon({ size = 15 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="9" cy="9" r="5.5" />
      <path d="M13.5 13.5L17 17" />
    </svg>
  );
}

export function BellIcon({ size = 16 }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M15 13.5H5C6 12.2 6.5 10.6 6.5 8.5C6.5 6.4 8 4.8 10 4.8C12 4.8 13.5 6.4 13.5 8.5C13.5 10.6 14 12.2 15 13.5Z" />
      <path d="M8.5 15.8C8.9 16.5 9.4 16.8 10 16.8C10.6 16.8 11.1 16.5 11.5 15.8" />
    </svg>
  );
}

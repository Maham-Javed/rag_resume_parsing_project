import { createClient } from '@supabase/supabase-js';

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL;
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY;

if (!supabaseUrl || !supabaseAnonKey) {
  console.warn('Supabase environment variables (VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY) are not set.');
}

/**
 * Shared Supabase JavaScript client used for frontend authentication
 * (sign-in, session persistence, and automatic JWT refresh).
 */
export const supabase = createClient(supabaseUrl || '', supabaseAnonKey || '');

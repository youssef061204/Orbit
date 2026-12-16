import "./orbit.css";
export const metadata = { title: "Orbit · Internship workspace", description: "A local internship application workspace" };
export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}

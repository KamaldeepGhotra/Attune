export default function PageHeader({ title, children }) {
  return (
    <div className="mb-6">
      <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{title}</h1>
      <p className="mt-2 text-gray-400">{children}</p>
    </div>
  );
}

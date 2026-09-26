import { Alert, Button, Card } from "@/components/ui";
import { signOut } from "./actions";
import { LoginForm } from "./LoginForm";

const ERRORS: Record<string, string> = {
  "ingen-tilgang": "Du er logget inn, men står ikke på listen over admins. Be en av de andre legge deg til.",
  lenke: "Innloggingslenken er ugyldig eller utløpt. Be om en ny.",
};

export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const { error } = await searchParams;
  const message = typeof error === "string" ? ERRORS[error] : undefined;

  return (
    <main className="flex flex-1 items-center justify-center p-4">
      <Card className="w-full max-w-sm p-6">
        <h1 className="mb-1 text-xl font-semibold">Jobbfordeling</h1>
        <p className="mb-5 text-sm text-foreground/60">Logg inn med e-post – du får en lenke tilsendt.</p>
        {message && <Alert tone="red" className="mb-4">{message}</Alert>}
        {error === "ingen-tilgang" ? (
          <form action={signOut}>
            <Button className="w-full">Logg ut</Button>
          </form>
        ) : (
          <LoginForm />
        )}
      </Card>
    </main>
  );
}

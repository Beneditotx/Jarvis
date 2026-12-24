// Jarvis.exe: abre o Jarvis com dois cliques, sem janela preta. O instalar.bat compila com o csc.exe que vem no Windows (C# 5).
// Só dá a partida: quem roda é venv\Jarvis\Jarvis.exe, cópia assinada do Python (um .exe sem assinatura usando
// microfone e tela tende a ser barrado pelo antivírus). Se o Windows bloquear este, o iniciar.bat faz o mesmo.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Jarvis")]
[assembly: AssemblyProduct("Jarvis")]
[assembly: AssemblyDescription("Assistente de voz")]
[assembly: AssemblyVersion("1.0.0.0")]

static class Iniciador
{
    static readonly string Pasta = AppDomain.CurrentDomain.BaseDirectory;

    [STAThread]
    static void Main()
    {
        try
        {
            string motor = Path.Combine(Pasta, @"venv\Jarvis\Jarvis.exe");
            if (JaAberto())
                MessageBox.Show("O Jarvis já está aberto. Diga \"Hey Jarvis\" ou use o ícone ao lado do relógio.", "Jarvis",
                                MessageBoxButtons.OK, MessageBoxIcon.Information);
            else if (File.Exists(motor))
                Abrir(motor, "jarvis.py");
            else if (File.Exists(Path.Combine(Pasta, @"venv\Scripts\python.exe")))
                Abrir(Path.Combine(Pasta, "iniciar.bat"), "");  // 1ª vez: ele cria o venv\Jarvis\Jarvis.exe
            else if (MessageBox.Show("O Jarvis ainda não foi instalado neste PC. Instalar agora?\n\nBaixa cerca de 10 GB.", "Jarvis",
                                     MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                Abrir(Path.Combine(Pasta, "instalar.bat"), "");
        }
        catch (Exception e)
        {
            MessageBox.Show("Não consegui abrir o Jarvis: " + e.Message + "\n\nTente pelo iniciar.bat.", "Jarvis",
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    static void Abrir(string programa, string argumentos)
    {
        Process.Start(new ProcessStartInfo(programa, argumentos) { WorkingDirectory = Pasta });
    }

    static bool JaAberto()
    {
        string venv = Path.Combine(Pasta, @"venv\");
        foreach (Process p in Process.GetProcessesByName("Jarvis"))
        {
            try
            {
                if (p.MainModule.FileName.StartsWith(venv, StringComparison.OrdinalIgnoreCase))
                    return true;
            }
            catch (Exception) { }  // fechou agora ou é de outro usuário
        }
        return false;
    }
}

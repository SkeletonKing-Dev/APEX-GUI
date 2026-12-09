using System.Collections.Generic;
using System.Text.Json;
using Cangi;
using Xunit;

public class FormatTests
{
    [Theory]
    [InlineData("^C^C_circle", "CIRCLE")]
    [InlineData("^C^C_circle _2p", "CIRCLE")]
    [InlineData("'_.zoom _e", "ZOOM")]
    [InlineData("^C^C_-layer", "LAYER")]
    [InlineData("^C^C._rectang", "RECTANG")]
    [InlineData("", "")]
    [InlineData("^C^C", "")]
    public void CommandOfMacro_matches_the_update_tool(string macro, string command)
    {
        Assert.Equal(command, Format.CommandOfMacro(macro));
    }

    [Fact]
    public void Numbers_and_points_as_the_qcad_plugin_writes_them()
    {
        Assert.Equal("80", Format.Num(80.0));
        Assert.Equal("0.3333", Format.Num(1.0 / 3));
        Assert.Equal("0", Format.Num(-0.00001));
        Assert.Equal("(0, 12.5)", Format.Pt(0, 12.5));
        Assert.Equal(90.0, Format.Deg(System.Math.PI / 2));
    }

    [Fact]
    public void Osnap_bits_and_units()
    {
        Assert.Equal(new List<string> { "Endpoint", "Center", "Intersection" }, Format.OsnapModes(1 | 4 | 32));
        Assert.True(Format.OsnapOn(37));
        Assert.False(Format.OsnapOn(37 | 16384));     // F3 off keeps the modes
        Assert.False(Format.OsnapOn(0));
        Assert.Equal("mm", Format.Units(4));
        Assert.Equal("in", Format.Units(1));
        Assert.Equal("unitless", Format.Units(0));
    }

    [Fact]
    public void Pgp_aliases_and_what_to_type()
    {
        var aliases = Format.ReadPgp("; Program aliases\r\nL,        *LINE\r\nC,        *CIRCLE\r\nCIR,      *CIRCLE\r\nnot an alias\n");
        Assert.Equal(new List<string> { "C", "CIR" }, aliases["CIRCLE"]);
        Assert.Equal("L", Format.Typed("LINE", aliases));
        Assert.Equal("RECTANG", Format.Typed("RECTANG", aliases));
        Assert.Equal("MOVE", Format.Typed("MOVE", null));
    }

    [Theory]
    [InlineData("Alt+Space", Format.ShortcutAlt, 0x20)]
    [InlineData("Ctrl+Shift+V", Format.ShortcutCtrl | Format.ShortcutShift, 'V')]
    [InlineData("ctrl+alt+f9", Format.ShortcutCtrl | Format.ShortcutAlt, 0x78)]
    [InlineData("Meta+1", Format.ShortcutWin, '1')]
    [InlineData("F12", 0, 0x7B)]
    [InlineData("Ctrl+PgDown", Format.ShortcutCtrl, 0x22)]
    [InlineData("Alt+`", Format.ShortcutAlt, 0xC0)]
    public void Voice_shortcut_as_the_apex_app_stores_it(string text, int modifiers, int key)
    {
        Assert.Equal((modifiers, key), Format.ParseShortcut(text));
    }

    [Theory]
    [InlineData("")]
    [InlineData(null)]
    [InlineData("Ctrl+K, Ctrl+V")]       // a sequence of key combinations
    [InlineData("Hyper+Space")]
    [InlineData("Alt+F25")]
    [InlineData("Alt+")]
    public void Voice_shortcut_that_is_not_one_key_combination(string text)
    {
        Assert.Equal((0, 0), Format.ParseShortcut(text));
    }

    [Fact]
    public void Labels_are_one_line_and_html_is_escaped()
    {
        Assert.Equal("Multiline Text", Format.CleanLabel("Multiline\nText "));
        Assert.Equal("a &lt;b&gt; &amp; c", Format.Escape("a <b> & c"));
    }
}

public class ChatViewTests
{
    static JsonElement Parse(string json) => JsonDocument.Parse(json).RootElement;

    const string Frame = @"{""op"": ""overlay"", ""seq"": 3, ""steps"": [
        {""id"": ""guide:chat"", ""kind"": ""chat"", ""priority"": 1, ""payload"": {
            ""backend"": ""qwen"", ""status"": {""state"": ""idle"", ""text"": """"},
            ""active"": {""turn"": 2, ""index"": 1, ""furthest"": 1},
            ""turns"": [
                {""id"": 1, ""role"": ""user"", ""origin"": ""autocad"", ""text"": ""draw a <plate>""},
                {""id"": 2, ""role"": ""guide"", ""title"": ""Plate"", ""steps"": [
                    {""instruction"": ""Start Rectangle (type REC).""}, {""instruction"": ""Type 0,0.""},
                    {""instruction"": ""Type @80,50.""}],
                 ""sources"": [{""title"": ""Rectangles and polygons in AutoCAD""}]},
                {""id"": 3, ""role"": ""guide"", ""kind"": ""note"", ""text"": ""Step skipped""}]}},
        {""id"": ""guide:panel"", ""kind"": ""panel"", ""priority"": 3, ""payload"": {""lines"": [""Step 2/3"", ""Type 0,0.""]}},
        {""id"": ""guide:tool"", ""kind"": ""highlight"", ""priority"": 5, ""payload"": {""tool"": ""RECTANG"", ""subtle"": false}}]}";

    [Fact]
    public void Reads_the_chat_the_step_and_the_tool_of_a_frame()
    {
        var (chat, lines, tool) = ChatView.Read(Parse(Frame));
        Assert.Equal(JsonValueKind.Object, chat.ValueKind);
        Assert.Equal(new List<string> { "Step 2/3", "Type 0,0." }, lines);
        Assert.Equal("RECTANG", tool);
        Assert.True(ChatView.HasPlan(chat));
        Assert.Equal("Model: qwen", ChatView.Status(chat));
    }

    [Fact]
    public void Conversation_html_matches_the_other_docks()
    {
        var (chat, _, _) = ChatView.Read(Parse(Frame));
        string html = ChatView.Html(chat);
        Assert.Contains("<span style='color:gray'>you:</span> <b>draw a &lt;plate&gt;</b>", html);
        Assert.Contains("<u>Plate</u>", html);
        Assert.Contains("<a href='goto:0' style='text-decoration:none;color:inherit'><span style='color:gray'>&#10003; Start Rectangle (type REC).</span></a>", html);
        Assert.Contains("<a href='goto:1' style='text-decoration:none;color:inherit'><b>&#9654; Type 0,0.</b></a>", html);
        Assert.Contains("<li>Type @80,50.</li>", html);                  // beyond furthest: no link
        Assert.Contains("Sources: Rectangles and polygons in AutoCAD", html);
        Assert.Contains("<i>Step skipped</i>", html);
    }

    [Fact]
    public void Empty_thinking_and_error_states()
    {
        Assert.Equal(ChatView.Empty, ChatView.Html(default));
        Assert.Equal(ChatView.Empty, ChatView.Html(Parse(@"{""turns"": []}")));
        Assert.Contains("Thinking...", ChatView.Html(Parse(@"{""turns"": [], ""status"": {""state"": ""thinking"", ""text"": ""Planning""}}")));
        Assert.Equal("Planning", ChatView.Status(Parse(@"{""status"": {""state"": ""thinking"", ""text"": ""Planning""}}")));
        Assert.Contains("color:#c62828'>Error: bad key", ChatView.Html(Parse(@"{""turns"": [{""role"": ""guide"", ""kind"": ""error"", ""text"": ""bad key""}]}")));
        Assert.False(ChatView.HasPlan(Parse(@"{""active"": null}")));
    }

    [Fact]
    public void Step_text_for_the_dock()
    {
        var lines = new List<string> { "Step 1/3", "Start Rectangle (type REC)." };
        Assert.Equal("Step 1/3\nStart Rectangle (type REC).\nTool: Rectangle. Where: Home tab > Draw panel, or type REC",
                     ChatView.StepText(lines, "Tool: Rectangle. Where: Home tab > Draw panel, or type REC"));
        Assert.Equal("Step 1/3\nStart Rectangle (type REC).", ChatView.StepText(lines, ""));
        Assert.Equal("", ChatView.StepText(new List<string>(), "x"));
    }
}

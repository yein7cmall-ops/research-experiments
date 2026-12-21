// Board-neutral physical interface. Supply the actual crystal and active-low reset pin constraints.
// No binding to guessed package, pinout or I/O standard. Set CLOCK_HZ to the verified oscillator.
module spark_top #(
    parameter integer CLOCK_HZ=50000000,
    parameter integer BAUD=115200
)(input wire clk, input wire reset_n, output wire uart_tx);
    localparam integer CPB=(CLOCK_HZ+BAUD/2)/BAUD;
    // Assert externally during start-up; synchronous release after three clocks.
    reg [2:0] reset_pipe;
    always @(posedge clk or negedge reset_n)
        if(!reset_n) reset_pipe<=3'b111;
        else reset_pipe<={reset_pipe[1:0],1'b0};
    wire rst=reset_pipe[2];
    wire [191:0] payload;
    wire valid,busy,fault,serial;
    agent_pair experiment(.clk(clk),.rst(rst),.busy(busy),.valid(valid),.payload(payload),.fault(fault));
    trace_uart #(.CLKS_PER_BIT(CPB)) tx_sink(.clk(clk),.rst(rst),.start(valid),.payload(payload),.busy(busy),.tx(serial));
    // Persistent break, not fabricated data, on internal synchronization/overflow faults.
    assign uart_tx=fault?1'b0:serial;
endmodule

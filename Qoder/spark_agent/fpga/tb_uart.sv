`timescale 1ns/1ps

module tb_uart;
    parameter integer CLKS_PER_BIT = 5;
    localparam integer FRAME_CLOCKS = 27 * 10 * CLKS_PER_BIT;

    logic clk, rst, start;
    logic [191:0] payload;
    wire busy, tx;

    trace_uart #(.CLKS_PER_BIT(CLKS_PER_BIT)) dut (
        .clk(clk), .rst(rst), .start(start), .payload(payload),
        .busy(busy), .tx(tx)
    );

    initial clk = 1'b0;
    always #5 clk = ~clk;

    initial begin : watchdog
        #(10 * (4 * FRAME_CLOCKS + 100));
        $fatal(1, "UART watchdog timeout");
    end

    // Drive and observe on falling edges, away from DUT register updates.
    task automatic check_idle;
        begin
            if (busy !== 1'b0 || tx !== 1'b1)
                $fatal(1, "Expected idle at %0t: busy=%b tx=%b", $time, busy, tx);
        end
    endtask

    task automatic launch(input logic [191:0] data);
        begin
            check_idle();
            payload = data;
            start = 1'b1;
            @(negedge clk);
            start = 1'b0;
            payload = ~data; // The whole frame must use the captured value.
            if (busy !== 1'b1 || tx !== 1'b0)
                $fatal(1, "Missing first start bit at %0t", $time);
        end
    endtask

    task automatic check_frame(input logic [191:0] data, input logic inject);
        integer n, b, k;
        logic [7:0] decoded, expected, parity_byte;
        logic sample_bit;
        begin
            parity_byte = 8'd0;
            launch(data);
            for (n = 0; n < 27; n = n + 1) begin
                for (b = 0; b < 10; b = b + 1) begin
                    sample_bit = tx;
                    for (k = 0; k < CLKS_PER_BIT; k = k + 1) begin
                        if (busy !== 1'b1 || tx !== sample_bit)
                            $fatal(1, "Busy dropped or TX changed: byte=%0d bit=%0d tick=%0d", n, b, k);
                        // Attempt reentry during data and on the final busy edge.
                        start = inject && ((n == 8 && b == 4 && k == 0) ||
                                           (n == 26 && b == 9 && k == CLKS_PER_BIT-1));
                        @(negedge clk);
                    end
                    if (b == 0) begin
                        if (sample_bit !== 1'b0) $fatal(1, "Bad start at byte %0d", n);
                    end else if (b == 9) begin
                        if (sample_bit !== 1'b1) $fatal(1, "Bad stop at byte %0d", n);
                    end else begin
                        decoded[b-1] = sample_bit;
                    end
                end
                case (n)
                    0:  expected = 8'ha5;
                    1:  expected = 8'h5a;
                    26: expected = parity_byte;
                    default: begin
                        expected = data[8*(n-2) +: 8];
                        parity_byte = parity_byte ^ decoded;
                    end
                endcase
                if (decoded !== expected)
                    $fatal(1, "Byte %0d: got %02h, expected %02h", n, decoded, expected);
            end
            start = 1'b0;
            check_idle();
            if (inject) begin
                repeat (12 * CLKS_PER_BIT) begin
                    @(negedge clk);
                    check_idle(); // No queued request after the last stop bit.
                end
            end
        end
    endtask

    initial begin : stimulus
        rst = 1'b1;
        start = 1'b0;
        payload = 192'd0;
        repeat (2) @(negedge clk);
        check_idle();
        rst = 1'b0;
        @(negedge clk);
        check_idle();

        check_frame(192'h17161514_13121110_0f0e0d0c_0b0a0908_07060504_03020181, 1'b1);
        check_frame(192'd0, 1'b0);

        // Abort while TX is low inside the first payload byte.
        launch(192'd0);
        repeat (23 * CLKS_PER_BIT) @(negedge clk);
        if (busy !== 1'b1 || tx !== 1'b0) $fatal(1, "Bad state before reset");
        rst = 1'b1;
        start = 1'b1;
        #1;
        if (busy !== 1'b1 || tx !== 1'b0) $fatal(1, "Reset acted asynchronously");
        @(negedge clk);
        check_idle();
        rst = 1'b0;
        start = 1'b0;
        repeat (3) begin
            @(negedge clk);
            check_idle();
        end
        check_frame(192'h80ff017e_55aa0091_deadbeef_01234567_89abcdef_f00dcafe, 1'b0);
        $display("PASS: tb_uart");
        $finish;
    end
endmodule

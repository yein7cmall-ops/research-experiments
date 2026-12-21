`timescale 1ns/1ps

module trace_uart #(
    parameter integer CLKS_PER_BIT = 434
)(
    input  wire         clk,
    input  wire         rst,
    input  wire         start,
    input  wire [191:0] payload,
    output wire         busy,
    output wire         tx
);
    // Verilog-2001 counter sizing, including CLKS_PER_BIT = 1.
    function integer counter_width;
        input integer value;
        begin
            counter_width = 1;
            while (value > 1) begin
                value = value >> 1;
                counter_width = counter_width + 1;
            end
        end
    endfunction

    localparam integer LAST_TICK = CLKS_PER_BIT - 1;
    localparam integer WIDTH = counter_width(LAST_TICK);

    reg [WIDTH-1:0] tick;
    reg [3:0]       bit_index;
    reg [4:0]       byte_index;
    reg [191:0]     remaining;
    reg [7:0]       checksum;
    reg [9:0]       serial;
    reg             active;

    assign busy = active;
    assign tx   = serial[0];

    always @(posedge clk) begin
        if (rst) begin
            active     <= 1'b0;
            serial     <= 10'h3ff;
            tick       <= {WIDTH{1'b0}};
            bit_index  <= 4'd0;
            byte_index <= 5'd0;
            remaining  <= 192'd0;
            checksum   <= 8'd0;
        end else if (!active) begin
            if (start) begin
                active     <= 1'b1;
                serial     <= {1'b1, 8'ha5, 1'b0};
                tick       <= {WIDTH{1'b0}};
                bit_index  <= 4'd0;
                byte_index <= 5'd0;
                remaining  <= payload;
                checksum   <= 8'd0;
            end
        end else if (tick == LAST_TICK[WIDTH-1:0]) begin
            tick <= {WIDTH{1'b0}};
            if (bit_index != 4'd9) begin
                serial    <= {1'b1, serial[9:1]};
                bit_index <= bit_index + 1'b1;
            end else begin
                // The current stop bit has occupied its full bit period.
                bit_index  <= 4'd0;
                byte_index <= byte_index + 1'b1;
                case (byte_index)
                    5'd0:  serial <= {1'b1, 8'h5a, 1'b0};
                    5'd25: serial <= {1'b1, checksum, 1'b0};
                    5'd26: begin
                        active <= 1'b0;
                        serial <= 10'h3ff;
                    end
                    default: begin // Bytes 1..24 each load one payload byte.
                        serial    <= {1'b1, remaining[7:0], 1'b0};
                        checksum  <= checksum ^ remaining[7:0];
                        remaining <= {8'd0, remaining[191:8]};
                    end
                endcase
            end
        end else begin
            tick <= tick + 1'b1;
        end
    end
endmodule
